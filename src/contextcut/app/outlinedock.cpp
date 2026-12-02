/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "outlinedock.h"
#include "bin/projectclip.h"
#include "bin/projectitemmodel.h"
#include "core.h"
#include "doc/kdenlivedoc.h"
#include "mainwindow.h"

#include <KActionCollection>
#include <KLocalizedString>
#include <KStandardAction>
#include <QAction>
#include <QDateTime>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QHeaderView>
#include <QJsonArray>
#include <QJsonDocument>
#include <QItemSelectionModel>
#include <QLabel>
#include <QPushButton>
#include <QSaveFile>
#include <QSet>
#include <QSignalBlocker>
#include <QTableWidget>
#include <QThread>
#include <QVBoxLayout>
#include <limits>

#ifdef Q_OS_WIN
#include <qt_windows.h>
#else
#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>
#endif

namespace ContextCut {

class OutlineTable : public QTableWidget
{
public:
    using QTableWidget::QTableWidget;

    bool editing() const { return state() == EditingState; }
};

namespace {

enum Column { Number, Role, Title, Ranges, Pov, Style, Reason, Status, Note, ColumnCount };

const QHash<QString, QString> &roles()
{
    static const QHash<QString, QString> labels{
        {QStringLiteral("hook"), i18n("Mở đầu")},   {QStringLiteral("context"), i18n("Bối cảnh")},           {QStringLiteral("body"), i18n("Thân")},
        {QStringLiteral("climax"), i18n("Cao trào")}, {QStringLiteral("meanwhile"), i18n("Trong lúc đó")}, {QStringLiteral("ending"), i18n("Kết")},
    };
    return labels;
}

const QHash<QString, QString> &styles()
{
    static const QHash<QString, QString> labels{
        {QStringLiteral("normal"), i18n("Thường")},
        {QStringLiteral("beat_montage"), i18n("Montage theo phách")},
        {QStringLiteral("irony_cut"), i18n("Cú cắt mỉa")},
        {QStringLiteral("meanwhile"), i18n("Trong lúc đó")},
        {QStringLiteral("title_card"), i18n("Thẻ chữ")},
    };
    return labels;
}

const QHash<QString, QString> &statuses()
{
    static const QHash<QString, QString> labels{
        {QStringLiteral("proposed"), i18n("Đề xuất")},
        {QStringLiteral("approved"), i18n("Đã duyệt")},
        {QStringLiteral("rejected"), i18n("Bỏ")},
        {QStringLiteral("built"), i18n("Đã dựng")},
    };
    return labels;
}

const QHash<QString, QColor> StatusColors{
    {QStringLiteral("proposed"), QColor(185, 142, 42, 45)},
    {QStringLiteral("approved"), QColor(45, 162, 77, 45)},
    {QStringLiteral("rejected"), QColor(195, 79, 67, 45)},
    {QStringLiteral("built"), QColor(53, 132, 208, 45)},
};

QString outlinePath(KdenliveDoc *doc)
{
    const QString path = doc ? doc->url().toLocalFile() : QString();
    if (path.isEmpty()) {
        return {};
    }
    const QFileInfo info(path);
    return info.absolutePath() + QLatin1Char('/') + info.completeBaseName() + QStringLiteral(".contextcut/outline.json");
}

bool isString(const QJsonValue &value, int limit = -1)
{
    return value.isString() && (limit < 0 || value.toString().toUcs4().size() <= limit);
}

QString schemaError(const QJsonObject &outline)
{
    if (outline.value(QLatin1String("version")).toInteger(-1) != 1 || outline.value(QLatin1String("rev")).toInteger(-1) < 1) {
        return i18n("Cần version bằng 1 và rev là số nguyên dương.");
    }
    const QString author = outline.value(QLatin1String("updated_by")).toString();
    const QString timestamp = outline.value(QLatin1String("updated_at")).toString();
    const QDateTime updatedAt = QDateTime::fromString(timestamp, Qt::ISODate);
    if ((author != QLatin1String("ai") && author != QLatin1String("app")) || !timestamp.contains(QLatin1Char('T')) || !updatedAt.isValid() ||
        updatedAt.timeSpec() == Qt::LocalTime) {
        return i18n("Cần updated_by là ai hoặc app và updated_at có múi giờ.");
    }
    if (!isString(outline.value(QLatin1String("title")), 120) || !isString(outline.value(QLatin1String("game")))) {
        return i18n("Cần title tối đa 120 ký tự và game là chuỗi.");
    }
    const QJsonValue segmentsValue = outline.value(QLatin1String("segments"));
    const QJsonArray segments = segmentsValue.toArray();
    if (!segmentsValue.isArray() || segments.size() > 200) {
        return i18n("segments phải là danh sách tối đa 200 đoạn.");
    }
    QSet<QString> ids;
    for (int row = 0; row < segments.size(); ++row) {
        const QJsonObject segment = segments.at(row).toObject();
        const QString id = segment.value(QLatin1String("id")).toString();
        if (id.trimmed().isEmpty() || ids.contains(id)) {
            return i18n("Đoạn %1 có id rỗng hoặc trùng.", row + 1);
        }
        ids.insert(id);
        if (!roles().contains(segment.value(QLatin1String("role")).toString()) || !styles().contains(segment.value(QLatin1String("style")).toString()) ||
            !statuses().contains(segment.value(QLatin1String("status")).toString())) {
            return i18n("Đoạn %1 có vai trò, kiểu hoặc trạng thái không hợp lệ.", row + 1);
        }
        if (!isString(segment.value(QLatin1String("title")), 120) || !isString(segment.value(QLatin1String("reason")), 500) ||
            !isString(segment.value(QLatin1String("user_note")), 1000) || !isString(segment.value(QLatin1String("pov")))) {
            return i18n("Đoạn %1 có tiêu đề, lý do, ghi chú hoặc POV không hợp lệ.", row + 1);
        }
        const QJsonValue music = segment.value(QLatin1String("music"));
        const QJsonValue built = segment.value(QLatin1String("built"));
        const QJsonObject buildInfo = built.toObject();
        if ((!music.isNull() && !music.isString()) ||
            (!built.isNull() && (!isString(buildInfo.value(QLatin1String("label"))) || !isString(buildInfo.value(QLatin1String("batch_id")))))) {
            return i18n("Đoạn %1 có music hoặc built không hợp lệ.", row + 1);
        }
        const QJsonValue rangesValue = segment.value(QLatin1String("ranges"));
        const QJsonArray ranges = rangesValue.toArray();
        if (!rangesValue.isArray() || ranges.size() > 100) {
            return i18n("Đoạn %1 cần danh sách ranges tối đa 100 khoảng.", row + 1);
        }
        for (int index = 0; index < ranges.size(); ++index) {
            const QJsonObject span = ranges.at(index).toObject();
            const qint64 start = span.value(QLatin1String("start_f")).toInteger(-1);
            const qint64 end = span.value(QLatin1String("end_f")).toInteger(-1);
            if (span.value(QLatin1String("recording")).toString().trimmed().isEmpty() || !isString(span.value(QLatin1String("note"))) ||
                start < 0 || start >= end) {
                return i18n("Đoạn %1 có khoảng %2 không hợp lệ.", row + 1, index + 1);
            }
        }
    }
    return {};
}

QJsonObject readOutline(const QString &path, QString &error)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) {
        const QFileInfo info(path);
        if (file.error() == QFileDevice::PermissionsError || info.exists() || info.isSymLink()) {
            error = i18n("Không mở được outline.json (%1).", file.errorString());
        }
        return {};
    }
    const QByteArray contents = file.readAll();
    if (file.error() != QFileDevice::NoError) {
        error = i18n("Không đọc được outline.json (%1).", file.errorString());
        return {};
    }
    QJsonParseError parseError;
    const QJsonDocument doc = QJsonDocument::fromJson(contents, &parseError);
    if (parseError.error != QJsonParseError::NoError || !doc.isObject()) {
        error = i18n("outline.json phải chứa một đối tượng JSON hợp lệ.");
        return {};
    }
    const QJsonObject outline = doc.object();
    error = schemaError(outline);
    return error.isEmpty() ? outline : QJsonObject();
}

// Cùng khóa với Python: byte đầu trên Windows, flock trên Unix. Đóng tệp sẽ nhả khóa.
class OutlineWriteLock
{
public:
    explicit OutlineWriteLock(const QString &path)
    {
#ifdef Q_OS_WIN
        m_handle = CreateFileW(reinterpret_cast<LPCWSTR>(path.utf16()), GENERIC_READ | GENERIC_WRITE,
                               FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
#else
        m_handle = open(QFile::encodeName(path).constData(), O_RDWR | O_CREAT | O_CLOEXEC, 0666);
#endif
    }

    ~OutlineWriteLock()
    {
#ifdef Q_OS_WIN
        if (m_handle != INVALID_HANDLE_VALUE) {
            CloseHandle(m_handle);
        }
#else
        if (m_handle >= 0) {
            close(m_handle);
        }
#endif
    }

    bool acquire() const
    {
#ifdef Q_OS_WIN
        if (m_handle == INVALID_HANDLE_VALUE) {
            return false;
        }
#else
        if (m_handle < 0) {
            return false;
        }
#endif
        QElapsedTimer wait;
        wait.start();
        do {
#ifdef Q_OS_WIN
            OVERLAPPED region{};
            if (LockFileEx(m_handle, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &region) != 0) {
                return true;
            }
#else
            if (flock(m_handle, LOCK_EX | LOCK_NB) == 0) {
                return true;
            }
#endif
            QThread::msleep(10);
        } while (wait.elapsed() < 200);
        return false;
    }

private:
    Q_DISABLE_COPY_MOVE(OutlineWriteLock)
#ifdef Q_OS_WIN
    HANDLE m_handle;
#else
    int m_handle;
#endif
};

QString timecode(qint64 frame, std::pair<int, int> fps)
{
    const auto [num, den] = fps;
    if (num <= 0 || den <= 0) {
        return QStringLiteral("–");
    }
    const qint64 partial = frame % num * den / num;
    const qint64 limit = std::numeric_limits<qint64>::max();
    const qint64 seconds = frame / num <= (limit - partial) / den ? frame / num * den + partial : limit;
    return QStringLiteral("%1:%2").arg(seconds / 60, 2, 10, QLatin1Char('0')).arg(seconds % 60, 2, 10, QLatin1Char('0'));
}

} // namespace

OutlineDock::OutlineDock(MainWindow *window)
    : QWidget(window)
    , m_header(new QLabel(this))
    , m_hint(new QLabel(this))
    , m_status(new QLabel(this))
    , m_table(new OutlineTable(0, ColumnCount, this))
    , m_approve(new QPushButton(i18n("Duyệt"), this))
    , m_reject(new QPushButton(i18n("Bỏ"), this))
    , m_approveAll(new QPushButton(i18n("Duyệt tất cả đề xuất"), this))
    , m_preview(new QPushButton(i18n("Xem"), this))
{
    auto *layout = new QVBoxLayout(this);
    for (QLabel *label : {m_header, m_hint, m_status}) {
        label->setTextFormat(Qt::PlainText);
        label->setWordWrap(true);
    }
    m_hint->setAlignment(Qt::AlignCenter);
    layout->addWidget(m_header);
    layout->addWidget(m_hint, 1);
    layout->addWidget(m_table, 1);

    auto *buttons = new QHBoxLayout;
    buttons->addWidget(m_approve);
    buttons->addWidget(m_reject);
    buttons->addWidget(m_approveAll);
    buttons->addWidget(m_preview);
    buttons->addStretch();
    layout->addLayout(buttons);
    layout->addWidget(m_status);

    m_table->setHorizontalHeaderLabels({i18n("#"), i18n("Vai trò"), i18n("Đoạn"), i18n("Khoảng"), i18n("POV"), i18n("Kiểu"),
                                        i18n("Lý do"), i18n("Trạng thái"), i18n("Ghi chú")});
    m_table->verticalHeader()->hide();
    m_table->setMinimumHeight(180); // lần đầu dock nổi (chưa có trong bố cục đã lưu): đủ thấy vài đoạn
    m_table->horizontalHeader()->setStretchLastSection(true);
    m_table->horizontalHeader()->setSectionResizeMode(Number, QHeaderView::ResizeToContents);
    m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_table->setSelectionMode(QAbstractItemView::ExtendedSelection);
    m_table->setEditTriggers(QAbstractItemView::DoubleClicked | QAbstractItemView::EditKeyPressed);
    connect(m_table, &QTableWidget::itemSelectionChanged, this, &OutlineDock::updateButtons);
    connect(m_table, &QTableWidget::itemChanged, this, [this](QTableWidgetItem *item) {
        if (item->column() == Note) {
            const int row = item->row();
            const QString note = item->text();
            const auto rev = m_outline.value(QLatin1String("rev")).toInteger();
            const auto document = m_document;
            const QString path = m_outlinePath;
            // Đợi editor đóng trước khi nạp lại bảng. Giữ phiên bản mà ô ghi chú đã hiển thị.
            QTimer::singleShot(0, this, [this, row, note, rev, document, path] {
                if (document != m_document || path != m_outlinePath) {
                    m_status->setText(i18n("Project vừa thay đổi, chọn lại đoạn trong dàn ý."));
                    return;
                }
                if (rev != m_outline.value(QLatin1String("rev")).toInteger()) {
                    m_status->setText(i18n("Dàn ý vừa được AI sửa, bấm lại."));
                    return;
                }
                saveEdit([row, &note](int index, QJsonObject &segment) {
                    if (row != index || segment.value(QLatin1String("user_note")).toString() == note) {
                        return false;
                    }
                    segment.insert(QStringLiteral("user_note"), note);
                    return true;
                });
            });
        }
    });
    connect(m_approve, &QPushButton::clicked, this, [this] { setStatus(QStringLiteral("approved")); });
    connect(m_reject, &QPushButton::clicked, this, [this] { setStatus(QStringLiteral("rejected")); });
    connect(m_approveAll, &QPushButton::clicked, this, [this] { setStatus(QStringLiteral("approved"), true); });
    connect(m_preview, &QPushButton::clicked, this, &OutlineDock::preview);

    m_reloadTimer.setSingleShot(true);
    m_reloadTimer.setInterval(150);
    connect(&m_reloadTimer, &QTimer::timeout, this, &OutlineDock::reload);
    const auto scheduleReload = [this] { m_reloadTimer.start(); };
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, [this, scheduleReload](const QString &path) {
        if (m_watcher.files().contains(path)) {
            m_watcher.removePath(path);
        }
        scheduleReload();
    });
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, scheduleReload);
    connect(pCore.get(), &Core::GUISetupDone, this, scheduleReload);
    connect(pCore.get(), &Core::loadingMessageHide, this, scheduleReload);
    connect(pCore.get(), &Core::updateProjectTimecode, this, scheduleReload);
    // Lưu lần đầu và Lưu thành đặt URL mới rồi cập nhật tiêu đề cửa sổ.
    connect(window, &QWidget::windowTitleChanged, this, scheduleReload);
    connect(pCore.get(), &Core::GUISetupDone, this, [this, window, scheduleReload] {
        // Lưu thành cùng tên ở thư mục khác có thể giữ nguyên tiêu đề và trạng thái đã lưu.
        for (auto id : {KStandardAction::Save, KStandardAction::SaveAs}) {
            if (QAction *action = window->actionCollection()->action(KStandardAction::name(id))) {
                connect(action, &QAction::triggered, this, scheduleReload);
            }
        }
    }, Qt::SingleShotConnection);
    showOutline(i18n("Lưu project trước (Ctrl+S)…"));
}

void OutlineDock::reload()
{
    KdenliveDoc *doc = pCore->closing ? nullptr : pCore->currentDoc();
    if (doc && (doc->loading || doc->closing)) {
        doc = nullptr;
    }
    const QString path = outlinePath(doc);
    const auto fps = path.isEmpty() ? std::pair<int, int>{} : pCore->getProjectFpsInfo();
    const bool projectChanged = m_document != doc || m_outlinePath != path || m_fps != fps;
    if (!projectChanged && m_table->editing()) {
        m_reloadTimer.start();
        return;
    }
    if (m_document != doc) {
        disconnect(m_documentDestroyed);
        m_document = doc;
        if (doc) {
            // ProjectManager xóa document trước khi đặt con trỏ hiện tại thành null.
            m_documentDestroyed = connect(doc, &QObject::destroyed, this, [this] { m_reloadTimer.start(); });
        }
    }
    m_fps = fps;
    m_outlinePath = path;
    m_companionFolder = path.isEmpty() ? QString() : QFileInfo(path).absolutePath();
    m_projectFolder = m_companionFolder.isEmpty() ? QString() : QFileInfo(m_companionFolder).absolutePath();
    updateWatches();

    QString error;
    const QJsonObject outline = path.isEmpty() ? QJsonObject() : readOutline(path, error);
    if (!projectChanged && outline == m_outline && error.isEmpty() && !m_outline.isEmpty()) {
        return;
    }
    m_outline = outline;
    m_status->setText(error);
    if (path.isEmpty()) {
        showOutline(i18n("Lưu project trước (Ctrl+S)…"));
    } else if (outline.isEmpty()) {
        showOutline(error.isEmpty() ? i18n("Chưa có dàn ý. Nhờ AI đề xuất dàn ý (save_outline).") : i18n("Không đọc được dàn ý."));
    } else {
        showOutline();
    }
}

void OutlineDock::updateWatches()
{
    const QStringList watched = m_watcher.directories() + m_watcher.files();
    QStringList wanted;
    for (const QString &path : {m_projectFolder, m_companionFolder, m_outlinePath}) {
        if (!path.isEmpty() && QFileInfo::exists(path)) {
            wanted.append(path);
        }
    }
    for (const QString &path : watched) {
        if (!wanted.contains(path)) {
            m_watcher.removePath(path);
        }
    }
    // Đổi tệp nguyên tử làm watcher mất đường dẫn cũ. Thêm lại khi tệp xuất hiện.
    for (const QString &path : wanted) {
        if (!watched.contains(path)) {
            m_watcher.addPath(path);
        }
    }
}

void OutlineDock::showOutline(const QString &hint, bool keepSelection)
{
    const QSignalBlocker blocker(m_table);
    QList<int> selectedRows;
    if (keepSelection) {
        for (const QModelIndex &index : m_table->selectionModel()->selectedRows()) {
            selectedRows.append(index.row());
        }
    }
    const bool haveOutline = !m_outline.isEmpty();
    m_hint->setText(hint);
    m_hint->setVisible(!haveOutline);
    m_header->setVisible(haveOutline);
    m_table->setVisible(haveOutline);
    m_table->setRowCount(0);
    if (haveOutline) {
        const QString when = QDateTime::fromString(m_outline.value(QLatin1String("updated_at")).toString(), Qt::ISODate)
                                 .toLocalTime()
                                 .toString(QStringLiteral("HH:mm dd/MM"));
        const QString edited = m_outline.value(QLatin1String("updated_by")).toString() == QLatin1String("ai") ? i18n("AI sửa lúc %1", when)
                                                                                                           : i18n("Nhan sửa lúc %1", when);
        m_header->setText(i18n("%1 · rev %2 · %3", m_outline.value(QLatin1String("title")).toString(), m_outline.value(QLatin1String("rev")).toInteger(), edited));
        const QJsonArray segments = m_outline.value(QLatin1String("segments")).toArray();
        m_table->setRowCount(segments.size());
        for (int row = 0; row < segments.size(); ++row) {
            const QJsonObject segment = segments.at(row).toObject();
            const QString rowStatus = segment.value(QLatin1String("status")).toString();
            const QJsonArray ranges = segment.value(QLatin1String("ranges")).toArray();
            QStringList rangeTimes;
            for (const QJsonValue &range : ranges) {
                const QJsonObject span = range.toObject();
                rangeTimes << QStringLiteral("%1–%2").arg(timecode(span.value(QLatin1String("start_f")).toInteger(), m_fps),
                                                          timecode(span.value(QLatin1String("end_f")).toInteger(), m_fps));
            }
            const QString rangeText = rangeTimes.size() > 1 ? i18n("%1 khoảng", rangeTimes.size()) : rangeTimes.value(0);
            const QStringList cells{QString::number(row + 1),
                                    roles().value(segment.value(QLatin1String("role")).toString()),
                                    segment.value(QLatin1String("title")).toString(),
                                    rangeText,
                                    segment.value(QLatin1String("pov")).toString(),
                                    styles().value(segment.value(QLatin1String("style")).toString()),
                                    segment.value(QLatin1String("reason")).toString(),
                                    statuses().value(rowStatus),
                                    segment.value(QLatin1String("user_note")).toString()};
            for (int col = 0; col < ColumnCount; ++col) {
                auto *item = new QTableWidgetItem(cells.at(col));
                if (col != Note) {
                    item->setFlags(item->flags() & ~Qt::ItemIsEditable);
                }
                item->setBackground(StatusColors.value(rowStatus));
                item->setToolTip(col == Ranges ? rangeTimes.join(QLatin1Char('\n')) : cells.at(col));
                m_table->setItem(row, col, item);
            }
        }
    }
    for (int row : selectedRows) {
        m_table->selectionModel()->select(m_table->model()->index(row, 0), QItemSelectionModel::Select | QItemSelectionModel::Rows);
    }
    updateButtons();
}

void OutlineDock::updateButtons()
{
    const bool selected = m_table->selectionModel()->hasSelection();
    m_approve->setEnabled(selected);
    m_reject->setEnabled(selected);
    m_preview->setEnabled(selected);
    const QJsonArray segments = m_outline.value(QLatin1String("segments")).toArray();
    bool anyProposed = false;
    for (const QJsonValue &segment : segments) {
        if (segment.toObject().value(QLatin1String("status")).toString() == QLatin1String("proposed")) {
            anyProposed = true;
            break;
        }
    }
    m_approveAll->setEnabled(anyProposed);
}

bool OutlineDock::checkProject()
{
    auto *doc = pCore->closing ? nullptr : pCore->currentDoc();
    if (doc && m_document == doc && !doc->closing && !doc->loading && outlinePath(doc) == m_outlinePath && !m_outline.isEmpty()) {
        return true;
    }
    reload();
    m_status->setText(i18n("Project vừa thay đổi, chọn lại đoạn trong dàn ý."));
    return false;
}

void OutlineDock::saveEdit(const Edit &edit)
{
    if (!checkProject()) {
        return;
    }
    const auto rev = m_outline.value(QLatin1String("rev")).toInteger();
    QString error;
    QJsonObject current;
    {
        const OutlineWriteLock lock(QDir(m_companionFolder).filePath(QStringLiteral("outline.lock")));
        if (!lock.acquire()) {
            error = i18n("Không lấy được khóa ghi dàn ý. Thử lại.");
        } else {
            current = readOutline(m_outlinePath, error);
            if (error.isEmpty() && current.isEmpty()) {
                error = i18n("Dàn ý vừa bị xóa.");
            }
            if (error.isEmpty() && current.value(QLatin1String("rev")).toInteger() != rev) {
                error = i18n("Dàn ý vừa được AI sửa, bấm lại.");
            }
            if (error.isEmpty() && rev == std::numeric_limits<qint64>::max()) {
                error = i18n("Không thể tăng rev của dàn ý.");
            }
            if (error.isEmpty()) {
                QJsonArray segments = current.value(QLatin1String("segments")).toArray();
                bool changed = false;
                for (int row = 0; row < segments.size(); ++row) {
                    QJsonObject segment = segments.at(row).toObject();
                    if (edit(row, segment)) {
                        segments.replace(row, segment);
                        changed = true;
                    }
                }
                if (!changed) {
                    return;
                }
                current.insert(QStringLiteral("segments"), segments);
                current.insert(QStringLiteral("rev"), rev + 1);
                current.insert(QStringLiteral("updated_by"), QStringLiteral("app"));
                const QDateTime now = QDateTime::currentDateTime();
                current.insert(QStringLiteral("updated_at"), now.toOffsetFromUtc(now.offsetFromUtc()).toString(Qt::ISODate));
                error = schemaError(current);
                if (error.isEmpty()) {
                    QSaveFile file(m_outlinePath);
                    const QByteArray contents = QJsonDocument(current).toJson(QJsonDocument::Indented);
                    if (!file.open(QIODevice::WriteOnly) || file.write(contents) != contents.size() || !file.commit()) {
                        error = i18n("Không ghi được outline.json (%1).", file.errorString());
                    }
                }
            }
        }
    }
    if (!error.isEmpty()) {
        // Khôi phục cả ô ghi chú nếu vừa sửa mà chưa lưu được.
        m_outline = {};
        reload();
        m_status->setText(error);
        return;
    }
    m_outline = current;
    showOutline({}, true);
    m_status->setText(i18n("Đã lưu dàn ý."));
    updateWatches();
}

void OutlineDock::setStatus(const QString &status, bool allProposed)
{
    QSet<int> selected;
    for (const QModelIndex &index : m_table->selectionModel()->selectedRows()) {
        selected.insert(index.row());
    }
    saveEdit([&](int row, QJsonObject &segment) {
        const QString previous = segment.value(QLatin1String("status")).toString();
        if (previous == status || (allProposed ? previous != QLatin1String("proposed") : !selected.contains(row))) {
            return false;
        }
        segment.insert(QStringLiteral("status"), status);
        return true;
    });
}

void OutlineDock::preview()
{
    if (!checkProject()) {
        return;
    }
    const auto selected = m_table->selectionModel()->selectedRows();
    if (selected.isEmpty()) {
        return;
    }
    int row = selected.constFirst().row();
    for (const QModelIndex &index : selected) {
        row = qMin(row, index.row());
    }
    const QJsonObject segment = m_outline.value(QLatin1String("segments")).toArray().at(row).toObject();
    const QJsonArray ranges = segment.value(QLatin1String("ranges")).toArray();
    if (ranges.isEmpty()) {
        m_status->setText(i18n("Đoạn này chưa có khoảng để xem."));
        return;
    }
    const QJsonObject span = ranges.at(0).toObject();
    const QString id = span.value(QLatin1String("recording")).toString();
    const auto clip = pCore->projectItemModel()->getClipByBinID(id);
    if (!clip) {
        m_status->setText(i18n("Không tìm thấy bản ghi %1 trong bin.", id));
        return;
    }
    if (!clip->statusReady()) {
        m_status->setText(i18n("Bản ghi %1 chưa nạp xong hoặc không mở được.", id));
        return;
    }
    const int start = span.value(QLatin1String("start_f")).toInt(-1);
    const int end = span.value(QLatin1String("end_f")).toInt(-1);
    if (start < 0 || end < 0) {
        m_status->setText(i18n("Khoảng vượt giới hạn frame của Clip Monitor."));
        return;
    }
    pCore->selectBinClip(id, true, start, QPoint(start, end));
    m_status->clear();
}

} // namespace ContextCut
