/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "activitydock.h"
#include "contextcut/bridge/aibridgeserver.h"
#include "contextcut/model/editorreader.h"
#include "contextcut/ops/activitylog.h"
#include "core.h"
#include "mainwindow.h"
#include "monitor/monitor.h"
#include "outlinedock.h"
#include "timeline2/model/timelineitemmodel.hpp"

#include <KLocalizedString>
#include <QDateTime>
#include <QHeaderView>
#include <QIcon>
#include <QJsonObject>
#include <QLabel>
#include <QPainter>
#include <QPushButton>
#include <QSignalBlocker>
#include <QSplitter>
#include <QTextBrowser>
#include <QTreeWidget>
#include <QVBoxLayout>

namespace ContextCut {

namespace {

QString stateLabel(const QJsonObject &entry)
{
    const QString status = entry.value(QLatin1String("status")).toString();
    if (status == QLatin1String("kept")) {
        return i18n("Đã giữ");
    }
    if (status == QLatin1String("undone")) {
        return i18n("Đã hoàn tác");
    }
    if (status == QLatin1String("discarded")) {
        return i18n("Đã thay thế");
    }
    return entry.value(QLatin1String("historical")).toBool() ? i18n("Chưa duyệt") : i18n("Chờ duyệt");
}

QIcon stateIcon(const QString &status, const QPalette &palette)
{
    QPixmap mark(24, 24);
    mark.setDevicePixelRatio(2);
    mark.fill(Qt::transparent);
    QPainter painter(&mark);
    painter.setRenderHint(QPainter::Antialiasing);
    const bool dark = palette.color(QPalette::Base).lightness() < 128;
    if (status == QLatin1String("kept") || status == QLatin1String("pending")) {
        const QColor kept = dark ? QColor(81, 215, 171) : QColor(0, 123, 91);
        const QColor pending = dark ? QColor(255, 193, 91) : QColor(168, 99, 0);
        painter.setPen(Qt::NoPen);
        painter.setBrush(status == QLatin1String("kept") ? kept : pending);
    } else {
        painter.setPen(QPen(palette.color(QPalette::PlaceholderText), 1.5));
    }
    painter.drawEllipse(QPointF(6, 6), 3.75, 3.75);
    return QIcon(mark);
}

QString actionName(const QString &type)
{
    static const QHash<QString, QString> names{
        {QStringLiteral("cut_range"), i18n("Cắt đoạn")},          {QStringLiteral("split"), i18n("Tách clip")},
        {QStringLiteral("trim"), i18n("Chỉnh mép clip")},         {QStringLiteral("move"), i18n("Di chuyển clip")},
        {QStringLiteral("insert_clip"), i18n("Chèn clip")},       {QStringLiteral("add_music"), i18n("Thêm nhạc")},
        {QStringLiteral("title_card"), i18n("Thêm thẻ chữ")},     {QStringLiteral("caption"), i18n("Chèn chữ")},
        {QStringLiteral("pov_placeholder"), i18n("Chờ góc quay")}, {QStringLiteral("pov_switch"), i18n("Đổi góc quay")},
        {QStringLiteral("add_subtitles"), i18n("Thêm phụ đề")},   {QStringLiteral("clear_subtitles"), i18n("Xóa phụ đề")},
        {QStringLiteral("zoom"), i18n("Phóng hình")},             {QStringLiteral("add_markers"), i18n("Đánh dấu")},
        {QStringLiteral("import_media"), i18n("Nhập tư liệu")}};
    return names.value(type, type);
}

QString title(const QJsonObject &entry)
{
    const QString text = entry.value(QLatin1String("label")).toString();
    return text.startsWith(QLatin1String("AI: ")) ? text.mid(4) : text;
}

bool busy()
{
    const auto *server = AiBridgeServer::instance();
    return !pCore || pCore->closing || !pCore->guiReady() || (server && server->busy());
}

bool canSeek(const QJsonObject &entry, const QString &sequence, int duration)
{
    const qint64 frame = entry.value(QLatin1String("start_f")).toInteger(-1);
    const QString status = entry.value(QLatin1String("status")).toString();
    return frame >= 0 && frame < duration && !sequence.isEmpty() && entry.value(QLatin1String("sequence")).toString() == sequence &&
        (status == QLatin1String("kept") || status == QLatin1String("pending"));
}

} // namespace

ActivityDock::ActivityDock(MainWindow *window)
    : QTabWidget(window)
{
    setObjectName(QStringLiteral("contextcutActivity"));
    setMinimumHeight(360);
    auto *history = new QWidget(this);
    auto *layout = new QVBoxLayout(history);
    layout->setContentsMargins(8, 8, 8, 8);
    layout->setSpacing(6);
    m_connection = new QLabel(history);
    m_connection->setTextFormat(Qt::PlainText);
    auto *header = new QHBoxLayout;
    header->addWidget(m_connection, 1);
    m_latest = new QPushButton(QIcon::fromTheme(QStringLiteral("go-top")), i18n("Mới nhất"), history);
    m_latest->setFlat(true);
    m_latest->hide();
    header->addWidget(m_latest);
    layout->addLayout(header);

    m_empty = new QLabel(i18n("Chưa có đợt sửa nào.\n\nKhi AI chỉnh dự án, chọn một đợt ở đây để xem lý do, giữ lại hoặc hoàn tác."), history);
    m_empty->setAlignment(Qt::AlignCenter);
    m_empty->setWordWrap(true);
    m_empty->setMargin(16);
    layout->addWidget(m_empty, 1);

    m_splitter = new QSplitter(Qt::Vertical, history);
    m_splitter->setChildrenCollapsible(false);
    m_history = new QTreeWidget(m_splitter);
    m_history->setObjectName(QStringLiteral("contextcutBatchList"));
    m_history->setAccessibleName(i18n("Các đợt sửa của AI"));
    m_history->setHeaderLabels({i18n("Đợt sửa"), i18n("Trạng thái")});
    m_history->setRootIsDecorated(false);
    m_history->setUniformRowHeights(true);
    m_history->setSelectionMode(QAbstractItemView::SingleSelection);
    m_history->setTextElideMode(Qt::ElideRight);
    m_history->header()->setStretchLastSection(false);
    m_history->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    m_history->header()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
    m_history->setMinimumSize(180, 88);
    m_history->setIconSize(QSize(12, 12));

    auto *detail = new QWidget(m_splitter);
    auto *right = new QVBoxLayout(detail);
    right->setContentsMargins(0, 0, 0, 0);
    m_details = new QTextBrowser(detail);
    m_details->setAccessibleName(i18n("Lý do và thao tác"));
    m_details->setOpenLinks(false);
    m_details->setMinimumHeight(84);
    m_details->document()->setDocumentMargin(10);
    right->addWidget(m_details, 1);
    m_feedback = new QLabel(detail);
    m_feedback->setTextFormat(Qt::PlainText);
    m_feedback->setWordWrap(true);
    right->addWidget(m_feedback);
    auto *buttons = new QHBoxLayout;
    m_seek = new QPushButton(QIcon::fromTheme(QStringLiteral("media-seek-forward")), i18n("Tới mốc"), detail);
    m_keep = new QPushButton(QIcon::fromTheme(QStringLiteral("dialog-ok-apply")), i18n("Giữ"), detail);
    m_undo = new QPushButton(QIcon::fromTheme(QStringLiteral("edit-undo")), i18n("Hoàn tác"), detail);
    m_keep->setToolTip(i18n("Đánh dấu đã duyệt. Bạn vẫn có thể hoàn tác bằng Ctrl+Z."));
    m_undo->setToolTip(i18n("Hoàn tác đúng một đợt nếu đó là bước cuối cùng."));
    buttons->addWidget(m_seek);
    buttons->addStretch();
    buttons->addWidget(m_undo);
    buttons->addWidget(m_keep);
    right->addLayout(buttons);
    m_splitter->setSizes({130, 180});
    layout->addWidget(m_splitter, 1);
    m_splitter->hide();
    addTab(history, i18n("Lịch sử"));
    addTab(new OutlineDock(window), i18n("Dàn ý"));

    connect(m_history, &QTreeWidget::currentItemChanged, this, &ActivityDock::showSelection);
    connect(m_history, &QTreeWidget::itemActivated, this, &ActivityDock::seek);
    connect(m_latest, &QPushButton::clicked, this, [this] {
        m_history->setCurrentItem(m_history->topLevelItem(0));
        m_history->scrollToTop();
    });
    connect(m_seek, &QPushButton::clicked, this, &ActivityDock::seek);
    connect(m_undo, &QPushButton::clicked, this, [this] { review(false); });
    connect(m_keep, &QPushButton::clicked, this, [this] { review(true); });
    m_timer.setInterval(750);
    connect(&m_timer, &QTimer::timeout, this, &ActivityDock::refresh);
    connect(this, &QTabWidget::currentChanged, this, &ActivityDock::refresh);
}

QSize ActivityDock::sizeHint() const
{
    return {410, 480};
}

void ActivityDock::showEvent(QShowEvent *event)
{
    QTabWidget::showEvent(event);
    m_timer.start();
    QTimer::singleShot(0, this, [this] {
        refresh();
        // A restored floating group can be sized without its title bar. Only grow
        // the tool window if it actually clips the dock after layout.
        auto *host = window();
        if (isVisible() && host->windowType() == Qt::Tool) {
            const int overflow = mapTo(host, QPoint(0, height())).y() - host->contentsRect().bottom() - 1;
            if (overflow > 0) {
                host->resize(host->width(), host->height() + overflow + host->contentsMargins().bottom());
            }
        }
    });
}

void ActivityDock::hideEvent(QHideEvent *event)
{
    m_timer.stop();
    QTabWidget::hideEvent(event);
}

void ActivityDock::resizeEvent(QResizeEvent *event)
{
    QTabWidget::resizeEvent(event);
    m_splitter->setOrientation(width() >= 700 ? Qt::Horizontal : Qt::Vertical);
}

QString ActivityDock::selectedId() const
{
    const auto *item = m_history->currentItem();
    return item ? item->data(0, Qt::UserRole).toString() : QString();
}

void ActivityDock::refresh()
{
    if (!isVisible() || currentIndex() != 0 || busy() || m_keep->isDown() || m_undo->isDown() || m_seek->isDown()) {
        return;
    }
    const auto *server = AiBridgeServer::instance();
    const int clients = server ? server->authenticatedClients() : 0;
    m_connection->setText(!server ? i18n("Cầu nối AI chưa sẵn sàng")
                                  : clients ? i18n("Đã kết nối AI · %1 phiên", clients) : i18n("Sẵn sàng kết nối AI"));
    JsonRpc::RpcError error;
    const auto timeline = EditorReader::activeTimeline(error);
    const QString sequence = timeline ? timeline->uuid().toString() : QString();
    const int duration = timeline ? timeline->duration() : -1;
    const auto entries = timeline ? ActivityLog::entries() : QJsonArray();
    if (entries == m_entries && m_sequence == sequence && m_duration == duration) {
        return;
    }
    // Follow the newest edit, unless the user explicitly went back to an older one.
    const bool follow = m_history->indexOfTopLevelItem(m_history->currentItem()) <= 0;
    const QString selected = follow ? QString() : selectedId();
    const QSignalBlocker guard(m_history);
    m_entries = entries;
    m_sequence = sequence;
    m_duration = duration;
    m_history->clear();
    m_empty->setVisible(entries.isEmpty());
    m_latest->setVisible(entries.size() > 1);
    m_splitter->setVisible(!entries.isEmpty());
    QTreeWidgetItem *current = nullptr;
    for (const auto &value : entries) {
        const QJsonObject entry = value.toObject();
        const QString id = entry.value(QLatin1String("batch_id")).toString();
        auto *item = new QTreeWidgetItem(m_history, {title(entry), stateLabel(entry)});
        item->setData(0, Qt::UserRole, id);
        item->setIcon(0, stateIcon(entry.value(QLatin1String("status")).toString(), palette()));
        item->setSizeHint(0, QSize(0, m_history->fontMetrics().height() + 12));
        if (entry.value(QLatin1String("can_keep")).toBool()) {
            QFont font = item->font(0);
            font.setWeight(QFont::DemiBold);
            item->setFont(0, font);
        }
        if (id == selected) {
            current = item;
        }
    }
    m_history->setCurrentItem(current ? current : m_history->topLevelItem(0));
    if (!current) {
        m_history->scrollToTop();
    }
    showSelection();
}

void ActivityDock::showSelection()
{
    const int row = m_history->indexOfTopLevelItem(m_history->currentItem());
    if (row < 0 || row >= m_entries.size()) {
        return;
    }
    const auto entry = m_entries.at(row).toObject();
    m_latest->setEnabled(row != 0);
    const bool historical = entry.value(QLatin1String("historical")).toBool();
    const bool undo = entry.value(QLatin1String("can_undo")).toBool();
    const bool keep = entry.value(QLatin1String("can_keep")).toBool();
    m_undo->setEnabled(undo);
    m_keep->setEnabled(keep);
    m_seek->setEnabled(canSeek(entry, m_sequence, m_duration));
    const int frame = entry.value(QLatin1String("start_f")).toInt(-1);
    m_seek->setToolTip(m_seek->isEnabled() ? i18n("Tới khung hình %1", frame) : i18n("Không có mốc hợp lệ trong sequence hiện tại."));

    // Insert agent text as plain text. Do not interpret markup, links or external resources.
    m_details->clear();
    QTextCursor cursor(m_details->document());
    QTextCharFormat bold;
    bold.setFontWeight(QFont::DemiBold);
    const QTextCharFormat normal;
    QTextCharFormat heading = bold;
    heading.setProperty(QTextFormat::FontSizeAdjustment, 1);
    cursor.insertText(title(entry), heading);
    const QDateTime created = QDateTime::fromString(entry.value(QLatin1String("created_at")).toString(), Qt::ISODate);
    QStringList meta;
    if (created.isValid()) {
        meta << created.toLocalTime().toString(QStringLiteral("dd/MM/yyyy · HH:mm"));
    }
    if (frame >= 0 && m_sequence == entry.value(QLatin1String("sequence")).toString()) {
        meta << pCore->timecode().getTimecodeFromFrames(frame);
    }
    if (!meta.isEmpty()) {
        cursor.insertText(QStringLiteral("\n") + meta.join(QStringLiteral("   ·   ")), normal);
    }
    const QString why = entry.value(QLatin1String("reason")).toString().trimmed();
    if (!why.isEmpty()) {
        cursor.insertText(QStringLiteral("\n") + why, normal);
    }
    const QJsonArray operations = entry.value(QLatin1String("ops")).toArray();
    for (int i = 0; i < operations.size(); ++i) {
        const auto op = operations.at(i).toObject();
        const QString name = actionName(op.value(QLatin1String("type")).toString());
        cursor.insertText((i == 0 ? QStringLiteral("\n\n") : QStringLiteral("\n")) + QString::number(i + 1) + QStringLiteral(". ") + name, bold);
        const QString detail = op.value(QLatin1String("comment")).toString(op.value(QLatin1String("file")).toString());
        if (!detail.isEmpty()) {
            cursor.insertText(QStringLiteral(" · ") + detail, normal);
        }
        const QString reason = op.value(QLatin1String("reason")).toString().trimmed();
        if (!reason.isEmpty() && reason != why) {
            cursor.insertText(QStringLiteral(" — ") + reason, normal);
        }
    }
    m_details->moveCursor(QTextCursor::Start);
    QString hint;
    if (historical) {
        hint = i18n("Lịch sử từ phiên trước. Chỉ xem.");
    } else if (!undo && (keep || entry.value(QLatin1String("status")).toString() == QLatin1String("kept"))) {
        hint = i18n("Chỉ có thể hoàn tác bước cuối cùng.");
    }
    m_feedback->setText(hint);
    m_feedback->setVisible(!hint.isEmpty());
}

void ActivityDock::review(bool keep)
{
    const QString id = selectedId();
    if (busy() || id.isEmpty()) {
        return;
    }
    const bool ok = keep ? ActivityLog::keep(id) : ActivityLog::undo(id);
    refresh();
    if (!ok) {
        m_feedback->setText(i18n("Không thể sửa đợt đã chọn. Kiểm tra lại lịch sử."));
        m_feedback->show();
    }
}

void ActivityDock::seek()
{
    if (busy() || selectedId().isEmpty()) {
        return;
    }
    JsonRpc::RpcError error;
    const auto timeline = EditorReader::activeTimeline(error);
    if (!timeline) {
        return;
    }
    const auto entry = ActivityLog::status(selectedId());
    if (canSeek(entry, timeline->uuid().toString(), timeline->duration())) {
        if (auto *monitor = pCore->getMonitor(Kdenlive::ProjectMonitor)) {
            monitor->requestSeek(entry.value(QLatin1String("start_f")).toInt());
        }
    }
}

} // namespace ContextCut
