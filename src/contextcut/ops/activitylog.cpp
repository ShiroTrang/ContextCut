/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "activitylog.h"
#include "contextcut/model/editorreader.h"
#include "core.h"
#include "doc/docundostack.hpp"
#include "doc/kdenlivedoc.h"

#include <QApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QJsonDocument>
#include <QList>
#include <QLoggingCategory>
#include <QPointer>
#include <QScopedValueRollback>
#include <QUndoStack>
#include <QUuid>
#include <utility>

Q_LOGGING_CATEGORY(CC_ACTIVITY, "contextcut.activity", QtInfoMsg)

namespace ContextCut::ActivityLog {

namespace {

constexpr qsizetype VisibleLimit = 100;
constexpr qint64 EventLimit = 4 * 1024 * 1024;

const QString BatchId = QStringLiteral("batch_id");
const QString Status = QStringLiteral("status");
const QString Pending = QStringLiteral("pending");
const QString Kept = QStringLiteral("kept");
const QString Undone = QStringLiteral("undone");
const QString Discarded = QStringLiteral("discarded");

class BatchCommand : public FunctionalUndoCommand
{
public:
    BatchCommand(const Fun &undo, const Fun &redo, const QString &label, const QString &id)
        : FunctionalUndoCommand(undo, redo, label)
        , batchId(id)
    {
    }

    const QString batchId;
};

struct Entry
{
    QJsonObject data;
    bool historical{true};
    bool persisted{true};
    bool kept{false};
    bool inStack{false};
};

QPointer<KdenliveDoc> s_doc;
QPointer<DocUndoStack> s_stack;
QString s_path;
QHash<QString, Entry> s_entries;
QList<QString> s_order;
QList<QMetaObject::Connection> s_connections;
int s_batchEdits = 0;
bool s_reviewAction = false;
// The dock can refresh many times between edits. QJsonArray is implicitly shared.
// Invalidate on scope/stack changes, and check transient action availability on read.
QJsonArray s_visible;
bool s_visibleDirty = true;
bool s_visibleAvailable = false;

QString logPath(const KdenliveDoc *doc)
{
    if (!doc || !doc->url().isLocalFile()) {
        return {};
    }
    const QFileInfo project(doc->url().toLocalFile());
    if (project.fileName().isEmpty()) {
        return {};
    }
    return project.absolutePath() + QLatin1Char('/') + project.completeBaseName() + QStringLiteral(".contextcut/ai_log.jsonl");
}

bool safeLog(const QString &path, bool createDirectory)
{
    if (path.isEmpty()) {
        return false;
    }
    const QFileInfo file(path);
    const QFileInfo folder(file.absolutePath());
    if (folder.isSymLink() || folder.isJunction() || file.isSymLink() || file.isJunction() || (file.exists() && !file.isFile())) {
        return false;
    }
    return folder.isDir() || (createDirectory && !folder.exists() && QDir().mkpath(folder.absoluteFilePath()));
}

bool appendEvent(const QJsonObject &event)
{
    if (!safeLog(s_path, true)) {
        return false;
    }
    QFile file(s_path);
    if (!file.open(QIODevice::ReadWrite | QIODevice::Append)) {
        return false;
    }
    // A previous interrupted write may have left a partial line. Preserve the next record.
    QByteArray line;
    if (file.size() > 0 && (!file.seek(file.size() - 1) || file.read(1) != "\n")) {
        line.append('\n');
    }
    line.append(QJsonDocument(event).toJson(QJsonDocument::Compact));
    line.append('\n');
    return file.write(line) == line.size() && file.flush();
}

void persist(Entry &entry, bool stateChanged = false)
{
    if (s_path.isEmpty() || entry.historical || (entry.persisted && !stateChanged)) {
        return;
    }
    const QJsonObject event = entry.persisted ? QJsonObject{{BatchId, entry.data.value(BatchId)}, {Status, entry.data.value(Status)}} : entry.data;
    if (appendEvent(event)) {
        entry.persisted = true;
    } else {
        entry.persisted = false;
        qCWarning(CC_ACTIVITY) << "Could not append AI activity to the project companion file";
    }
}

void setStatus(Entry &entry, const QString &state)
{
    if (entry.data.value(Status) != state) {
        s_visibleDirty = true;
        entry.data.insert(Status, state);
        persist(entry, true);
    }
}

void loadHistory()
{
    if (!safeLog(s_path, false)) {
        return;
    }
    QFile file(s_path);
    if (!file.open(QIODevice::ReadOnly)) {
        return;
    }
    bool skipLine = false;
    for (QByteArray line = file.readLine(EventLimit); !line.isEmpty(); line = file.readLine(EventLimit)) {
        const bool complete = line.endsWith('\n') || file.atEnd();
        if (skipLine || !complete) {
            skipLine = !complete;
            continue;
        }
        const QJsonObject event = QJsonDocument::fromJson(line).object();
        const QString id = event.value(BatchId).toString();
        const QString state = event.value(Status).toString();
        if (QUuid(id).isNull() || (state != Pending && state != Kept && state != Undone && state != Discarded)) {
            continue;
        }
        auto entry = s_entries.find(id);
        if (entry != s_entries.end()) {
            if (entry->historical) {
                entry->data.insert(Status, state);
            }
        } else if ((event.value(QStringLiteral("start_f")).isNull() || event.value(QStringLiteral("start_f")).toInt(-1) >= 0) &&
                   event.value(QStringLiteral("label")).isString() && event.value(QStringLiteral("ops")).isArray() &&
                   event.value(QStringLiteral("reason")).isString() && event.value(QStringLiteral("sequence")).isString() &&
                   event.value(QStringLiteral("created_at")).isString()) {
            s_entries.insert(id, Entry{event});
            s_order.append(id);
        }
    }
}

const BatchCommand *commandAt(int index)
{
    return s_stack && index >= 0 && index < s_stack->count() ? dynamic_cast<const BatchCommand *>(s_stack->command(index)) : nullptr;
}

void syncScope();

void syncStack()
{
    syncScope();
    s_visibleDirty = true;
    if (!s_stack) {
        return;
    }
    QHash<QString, int> positions;
    const int applied = s_stack->index();
    for (int i = 0; i < s_stack->count(); ++i) {
        if (const auto *command = commandAt(i)) {
            positions.insert(command->batchId, i);
        }
    }
    for (Entry &entry : s_entries) {
        if (entry.historical) {
            continue;
        }
        const int position = positions.value(entry.data.value(BatchId).toString(), -1);
        const bool wasOnStack = entry.inStack;
        entry.inStack = position >= 0;
        if (entry.inStack) {
            setStatus(entry, position >= applied ? Undone : (entry.kept ? Kept : Pending));
        } else if (wasOnStack && s_stack->count() > 0 && entry.data.value(Status) == Undone) {
            // Some native callers push through QUndoStack instead of DocUndoStack::push.
            setStatus(entry, Discarded);
        }
    }
}

void syncScope()
{
    KdenliveDoc *doc = pCore && pCore->guiReady() && !pCore->closing ? pCore->currentDoc() : nullptr;
    const auto stack = doc ? doc->commandStack() : nullptr;
    const QString path = logPath(doc);
    const bool sameStack = doc && doc == s_doc.data() && stack.get() == s_stack.data();
    if (sameStack && s_path == path) {
        return;
    }
    if (!doc && !s_doc && s_connections.isEmpty()) {
        return;
    }

    // The first save gives an untitled document a companion directory. Save As from a
    // named document starts a separate history even though Kdenlive retains its undo stack.
    const bool firstSave = sameStack && s_path.isEmpty() && !path.isEmpty();
    s_visibleDirty = true;
    s_visible = {};
    const auto liveEntries = firstSave ? std::exchange(s_entries, {}) : QHash<QString, Entry>();
    const auto liveOrder = firstSave ? std::exchange(s_order, {}) : QList<QString>();
    s_entries.clear();
    s_order.clear();
    s_path = path;
    loadHistory();
    for (const QString &id : liveOrder) {
        if (!s_entries.contains(id)) {
            s_entries.insert(id, liveEntries.value(id));
            s_order.append(id);
        }
    }
    if (sameStack) {
        return;
    }
    for (const auto &connection : std::as_const(s_connections)) {
        QObject::disconnect(connection);
    }
    s_connections.clear();
    s_doc = doc;
    s_stack = stack.get();
    if (!stack) {
        return;
    }
    s_connections << QObject::connect(stack.get(), &QUndoStack::indexChanged, stack.get(), [](int) { syncStack(); });
    s_connections << QObject::connect(stack.get(), &DocUndoStack::invalidate, stack.get(), [](int index) {
        syncScope();
        for (int i = index; s_stack && i < s_stack->count(); ++i) {
            if (const auto *command = commandAt(i)) {
                auto entry = s_entries.find(command->batchId);
                if (entry != s_entries.end() && !entry->historical) {
                    entry->inStack = false;
                    setStatus(*entry, Discarded);
                }
            }
        }
    });
    s_connections << QObject::connect(doc, &KdenliveDoc::docModified, doc, [](bool modified) {
        if (!modified) {
            syncScope();
            for (const QString &id : std::as_const(s_order)) {
                persist(s_entries[id]);
            }
        }
    });
}

bool actionsAvailable()
{
    return s_doc && !s_doc->isBusy() && s_stack && !s_batchEdits && !s_reviewAction && !QApplication::activeModalWidget() &&
           EditorReader::currentTimeline();
}

QJsonObject snapshot(const Entry &entry, const BatchCommand *top, bool available)
{
    QJsonObject result = entry.data;
    const bool live = available && !entry.historical && entry.inStack;
    result.insert(QStringLiteral("historical"), entry.historical);
    result.insert(QStringLiteral("can_undo"), live && top && top->batchId == result.value(BatchId).toString());
    result.insert(QStringLiteral("can_keep"), live && result.value(Status) == Pending);
    return result;
}

} // namespace

BatchEdit::BatchEdit()
{
    ++s_batchEdits;
}

BatchEdit::~BatchEdit()
{
    --s_batchEdits;
}

QString push(const Fun &undo, const Fun &redo, const QString &label, const QString &reason, const QJsonArray &ops, int start, const QString &sequence)
{
    syncScope();
    const QString id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    QJsonObject data{{BatchId, id},
                     {QStringLiteral("label"), label},
                     {QStringLiteral("reason"), reason},
                     {QStringLiteral("ops"), ops},
                     {QStringLiteral("start_f"), start < 0 ? QJsonValue(QJsonValue::Null) : QJsonValue(start)},
                     {QStringLiteral("sequence"), sequence},
                     {QStringLiteral("created_at"), QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs)},
                     {Status, Pending}};
    s_entries.insert(id, Entry{data, false, false});
    s_visibleDirty = true;
    s_order.append(id);
    pCore->pushUndo(new BatchCommand(undo, redo, label, id));
    auto entry = s_entries.find(id);
    if (entry != s_entries.end()) {
        persist(*entry);
    }
    return id;
}

QJsonArray entries()
{
    syncScope();
    const bool available = actionsAvailable();
    if (!s_visibleDirty && available == s_visibleAvailable) {
        return s_visible;
    }
    QJsonArray result;
    const BatchCommand *top = available ? commandAt(s_stack->index() - 1) : nullptr;
    for (qsizetype i = s_order.size(); i > 0 && result.size() < VisibleLimit; --i) {
        result.append(snapshot(s_entries.constFind(s_order.at(i - 1)).value(), top, available));
    }
    s_visible = result;
    s_visibleAvailable = available;
    s_visibleDirty = false;
    return s_visible;
}

QJsonObject status(const QString &batchId)
{
    syncScope();
    const auto entry = s_entries.constFind(batchId);
    if (entry == s_entries.constEnd()) {
        return {};
    }
    const bool available = actionsAvailable();
    return snapshot(*entry, available ? commandAt(s_stack->index() - 1) : nullptr, available);
}

bool keep(const QString &batchId)
{
    if (!status(batchId).value(QStringLiteral("can_keep")).toBool()) {
        return false;
    }
    QScopedValueRollback guard(s_reviewAction, true);
    Entry &entry = s_entries[batchId];
    entry.kept = true;
    setStatus(entry, Kept);
    return true;
}

bool undo(const QString &batchId)
{
    if (!status(batchId).value(QStringLiteral("can_undo")).toBool()) {
        return false;
    }
    QScopedValueRollback guard(s_reviewAction, true);
    s_stack->undo();
    return true;
}

} // namespace ContextCut::ActivityLog
