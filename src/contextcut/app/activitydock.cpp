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
#include "utils/timecode.h"

#include <KLocalizedString>
#include <QAbstractButton>
#include <QApplication>
#include <QDateTime>
#include <QFocusEvent>
#include <QFontDatabase>
#include <QFrame>
#include <QHeaderView>
#include <QIcon>
#include <QJsonObject>
#include <QLabel>
#include <QPainter>
#include <QPainterPath>
#include <QPushButton>
#include <QScrollArea>
#include <QScrollBar>
#include <QSignalBlocker>
#include <QSplitter>
#include <QStackedWidget>
#include <QStyle>
#include <QTabBar>
#include <QTextBrowser>
#include <QTreeWidget>
#include <QVBoxLayout>
#include <utility>

namespace ContextCut {

namespace {

// Easy palette (P5b Figma 28).
const QColor Panel(0x16, 0x19, 0x1E);
const QColor CardColor(0x1E, 0x22, 0x28);
const QColor Pressed(0x26, 0x2B, 0x33);
const QColor Text(0xE8, 0xEB, 0xEF);
const QColor Muted(0x9B, 0xA3, 0xAE);
const QColor Disabled(0x5E, 0x66, 0x70);
const QColor Amber(0xF5, 0xBA, 0x55);
const QColor Green(0x51, 0xD7, 0xAB);
const QColor Neutral(0x4A, 0x52, 0x5D);
const QColor Focus(0x7F, 0xB8, 0xFF);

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

QString connectionText()
{
    const auto *server = AiBridgeServer::instance();
    const int clients = server ? server->authenticatedClients() : 0;
    return !server ? i18n("Cầu nối AI chưa sẵn sàng") : clients ? i18n("Đã kết nối AI · %1 phiên", clients) : i18n("Sẵn sàng kết nối AI");
}

/** HH:MM:SS on the active sequence, or an empty string when the batch has no valid mark there. */
QString markText(const QJsonObject &entry, const QString &sequence)
{
    const int frame = entry.value(QLatin1String("start_f")).toInt(-1);
    if (frame < 0 || sequence.isEmpty() || entry.value(QLatin1String("sequence")).toString() != sequence) {
        return {};
    }
    const double fps = pCore->getCurrentFps();
    return fps > 0 ? Timecode::getStringTimecode(frame, fps, false) : pCore->timecode().getTimecodeFromFrames(frame);
}

QFont uiFont(int pixels, QFont::Weight weight)
{
    static const bool beVietnam = QFontDatabase::hasFamily(QStringLiteral("Be Vietnam Pro"));
    QFont font;
    if (beVietnam) {
        font.setFamily(QStringLiteral("Be Vietnam Pro"));
    }
    font.setPixelSize(pixels);
    font.setWeight(weight);
    return font;
}

QFont monoFont(int pixels)
{
    static const bool jetBrains = QFontDatabase::hasFamily(QStringLiteral("JetBrains Mono"));
    QFont font = jetBrains ? QFont(QStringLiteral("JetBrains Mono")) : QFontDatabase::systemFont(QFontDatabase::FixedFont);
    font.setPixelSize(pixels);
    font.setWeight(QFont::Medium);
    return font;
}

/** Recolours a monochrome SVG from the ContextCut resources so it reads on the dark panel. */
QIcon tinted(const QString &path, const QColor &color)
{
    const QIcon source(path);
    QIcon result;
    if (source.isNull()) {
        return result;
    }
    for (const int pixels : {16, 24, 32, 48}) {
        for (const auto &[mode, tint] : {std::pair{QIcon::Normal, color}, std::pair{QIcon::Disabled, Disabled}}) {
            QPixmap pixmap = source.pixmap(QSize(pixels, pixels), 1.0);
            if (pixmap.isNull()) {
                continue;
            }
            QPainter painter(&pixmap);
            painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
            painter.fillRect(pixmap.rect(), tint);
            painter.end();
            result.addPixmap(pixmap, mode);
        }
    }
    return result;
}

void repolish(QWidget *widget)
{
    widget->style()->unpolish(widget);
    widget->style()->polish(widget);
    widget->update();
}

bool keyboardReason(Qt::FocusReason reason)
{
    return reason == Qt::TabFocusReason || reason == Qt::BacktabFocusReason || reason == Qt::ShortcutFocusReason;
}

// Selectors only reach the Easy header and review page; the outline page is a sibling and keeps its style.
QString easyStyle()
{
    return QStringLiteral(
        "#ccEasyHeader, QScrollArea#ccEasyScroll, #ccEasyContent { background: #16191E; border: none; }"
        "#ccEasyHeader QLabel, #ccEasyContent QLabel { color: #9BA3AE; background: transparent; }"
        "QLabel#ccEasyTitle, QLabel#ccEasyCardTitle, QLabel#ccEasySection { color: #E8EBEF; }"
        "QLabel#ccEasyFeedback { color: #F5BA55; }"
        "QPushButton[ccPill] { border: 2px solid transparent; border-radius: 16px; padding: 0px 10px; outline: none; }"
        "QPushButton[ccPill=\"primary\"] { background: #107353; color: #FFFFFF; }"
        "QPushButton[ccPill=\"primary\"]:hover { background: #158A63; }"
        "QPushButton[ccPill=\"primary\"]:pressed { background: #0C5C42; }"
        "QPushButton[ccPill=\"secondary\"] { background: #2C333C; color: #E8EBEF; }"
        "QPushButton[ccPill=\"secondary\"]:hover { background: #353D47; }"
        "QPushButton[ccPill=\"secondary\"]:pressed { background: #262B33; }"
        "QPushButton[ccPill=\"ghost\"] { background: #282E36; color: #9BA3AE; border-radius: 15px; }"
        "QPushButton[ccPill=\"ghost\"]:hover { color: #E8EBEF; }"
        "QPushButton[ccPill]:disabled { background: #20252B; color: #5E6670; }"
        "QPushButton[ccPill]:focus { border-color: #7FB8FF; }"
        "QPushButton[ccIconOnly=\"true\"] { padding: 0px; }"
        "QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; border: none; }"
        "QScrollBar::handle:vertical { background: #2C333C; border-radius: 2px; min-height: 24px; }"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; border: none; }"
        "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }");
}

QPushButton *pill(QWidget *parent, const char *kind, const QIcon &icon, const QString &text, int height)
{
    auto *button = new QPushButton(icon, text, parent);
    button->setProperty("ccPill", QString::fromLatin1(kind));
    // Mouse clicks do not take focus, so the focus outline only appears for keyboard users.
    button->setFocusPolicy(Qt::TabFocus);
    button->setCursor(Qt::PointingHandCursor);
    button->setAutoDefault(false);
    button->setIconSize(QSize(16, 16));
    button->setFixedHeight(height);
    button->setFont(uiFont(12, QFont::DemiBold));
    return button;
}

QLabel *label(QWidget *parent, const char *name, const QFont &font, bool wrap)
{
    auto *text = new QLabel(parent);
    text->setObjectName(QString::fromLatin1(name));
    text->setTextFormat(Qt::PlainText); // agent text is never interpreted as markup
    text->setFont(font);
    text->setWordWrap(wrap);
    text->setTextInteractionFlags(Qt::NoTextInteraction);
    if (wrap) {
        text->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
        text->setMinimumWidth(0);
    }
    return text;
}

/** One previous batch: status icon, elided title, timeline mark. Click to expand it in the card. */
class EasyRow final : public QAbstractButton
{
public:
    EasyRow(const QIcon &icon, const QString &text, const QString &mark, bool strong, QWidget *parent)
        : QAbstractButton(parent)
        , m_icon(icon)
        , m_text(text)
        , m_mark(mark)
        , m_strong(strong)
        , m_font(uiFont(13, QFont::Medium))
        , m_mono(monoFont(12))
    {
        setFocusPolicy(Qt::TabFocus);
        setCursor(Qt::PointingHandCursor);
        setAttribute(Qt::WA_Hover);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        setFixedHeight(44);
    }

    QSize sizeHint() const override { return {240, 44}; }
    QSize minimumSizeHint() const override { return {96, 44}; }

protected:
    void focusInEvent(QFocusEvent *event) override
    {
        m_keyboard = keyboardReason(event->reason());
        QAbstractButton::focusInEvent(event);
    }

    void focusOutEvent(QFocusEvent *event) override
    {
        m_keyboard = false;
        QAbstractButton::focusOutEvent(event);
    }

    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const QRectF box = QRectF(rect()).adjusted(1, 3, -1, -3);
        if (isDown() || underMouse()) {
            painter.setPen(Qt::NoPen);
            painter.setBrush(isDown() ? Pressed : CardColor);
            painter.drawRoundedRect(box, 6, 6);
        }
        if (m_keyboard && hasFocus()) {
            painter.setPen(QPen(Focus, 2));
            painter.setBrush(Qt::NoBrush);
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 6, 6);
        }
        m_icon.paint(&painter, QRect(5, (height() - 16) / 2, 16, 16));
        const int right = width() - 10;
        int markWidth = 0;
        if (!m_mark.isEmpty()) {
            painter.setFont(m_mono);
            painter.setPen(Muted);
            markWidth = QFontMetrics(m_mono).horizontalAdvance(m_mark);
            painter.drawText(QRect(right - markWidth, 0, markWidth, height()), Qt::AlignVCenter | Qt::AlignRight, m_mark);
            markWidth += 12;
        }
        const int left = 33;
        const int available = qMax(0, right - markWidth - left);
        painter.setFont(m_font);
        painter.setPen(m_strong ? Text : Muted);
        painter.drawText(QRect(left, 0, available, height()), Qt::AlignVCenter | Qt::AlignLeft,
                         QFontMetrics(m_font).elidedText(m_text, Qt::ElideRight, available));
    }

private:
    QIcon m_icon;
    QString m_text;
    QString m_mark;
    bool m_strong;
    bool m_keyboard{false};
    QFont m_font;
    QFont m_mono;
};

} // namespace

/** Flat rounded card with a 3 px status bar on the left edge. */
class EasyCard final : public QFrame
{
public:
    using QFrame::QFrame;

    void setAccent(const QColor &color)
    {
        if (color != m_accent) {
            m_accent = color;
            update();
        }
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        QPainterPath shape;
        shape.addRoundedRect(QRectF(rect()), 8, 8);
        painter.fillPath(shape, CardColor);
        painter.setClipPath(shape);
        painter.fillRect(QRect(0, 0, 3, height()), m_accent);
    }

private:
    QColor m_accent{Amber};
};

ActivityDock::ActivityDock(MainWindow *window)
    : QTabWidget(window)
{
    setObjectName(QStringLiteral("contextcutActivity"));
    setMinimumHeight(360);
    auto *history = new QWidget(this);
    m_proHistory = history;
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
    m_outline = new OutlineDock(window);
    addTab(history, i18n("Lịch sử"));
    addTab(m_outline, i18n("Dàn ý"));

    connect(m_history, &QTreeWidget::currentItemChanged, this, &ActivityDock::showSelection);
    connect(m_history, &QTreeWidget::itemActivated, this, [this] { seek(selectedId()); });
    connect(m_latest, &QPushButton::clicked, this, [this] {
        m_history->setCurrentItem(m_history->topLevelItem(0));
        m_history->scrollToTop();
    });
    connect(m_seek, &QPushButton::clicked, this, [this] { seek(selectedId()); });
    connect(m_undo, &QPushButton::clicked, this, [this] { review(selectedId(), false); });
    connect(m_keep, &QPushButton::clicked, this, [this] { review(selectedId(), true); });
    m_timer.setInterval(750);
    connect(&m_timer, &QTimer::timeout, this, &ActivityDock::refresh);
    connect(this, &QTabWidget::currentChanged, this, &ActivityDock::refresh);
}

QSize ActivityDock::sizeHint() const
{
    return m_easyMode ? QSize(336, 520) : QSize(410, 480);
}

void ActivityDock::setEasyMode(bool easy)
{
    if (easy == m_easyMode) {
        return;
    }
    const bool outline = currentWidget() == m_outline || (m_easyStack && m_easyStack->currentWidget() == m_outline);
    if (easy && !m_easy) {
        buildEasy();
    }
    {
        // Pages move between the tab bar and the Easy stack; widgets are reparented, never deleted.
        const QSignalBlocker guard(this);
        m_easyMode = easy;
        clear();
        if (easy) {
            m_easyStack->addWidget(m_outline);
            addTab(m_easy, i18n("Cần duyệt"));
            setTabBarAutoHide(true);
            tabBar()->hide();
            setDocumentMode(true);
            setMinimumHeight(0);
            m_easyStack->setCurrentWidget(outline ? m_outline : static_cast<QWidget *>(m_easyScroll));
        } else {
            m_easyStack->removeWidget(m_outline);
            addTab(m_proHistory, i18n("Lịch sử"));
            addTab(m_outline, i18n("Dàn ý"));
            setTabBarAutoHide(false);
            tabBar()->show();
            setDocumentMode(false);
            setMinimumHeight(360);
            setCurrentWidget(outline ? m_outline : m_proHistory);
        }
    }
    if (easy) {
        m_easyDirty = true;
        updateEasyHeader();
    } else {
        m_proDirty = true;
    }
    updateGeometry();
    refresh();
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

bool ActivityDock::eventFilter(QObject *watched, QEvent *event)
{
    if (m_easyScroll && watched == m_easyScroll->viewport() && event->type() == QEvent::Resize) {
        updateEasyCompact();
    }
    return QTabWidget::eventFilter(watched, event);
}

QString ActivityDock::selectedId() const
{
    const auto *item = m_history->currentItem();
    return item ? item->data(0, Qt::UserRole).toString() : QString();
}

bool ActivityDock::easyReviewShown() const
{
    return m_easyMode && m_easyStack && m_easyStack->currentWidget() == m_easyScroll;
}

void ActivityDock::refresh()
{
    const bool pro = !m_easyMode && currentIndex() == 0;
    const bool easy = easyReviewShown();
    if (!isVisible() || (!pro && !easy) || busy()) {
        return;
    }
    if (pro && (m_keep->isDown() || m_undo->isDown() || m_seek->isDown())) {
        return;
    }
    if (easy && (m_easyKeep->isDown() || m_easyUndo->isDown() || m_easySeek->isDown())) {
        return;
    }
    if (pro) {
        m_connection->setText(connectionText());
    }
    JsonRpc::RpcError error;
    const auto timeline = EditorReader::activeTimeline(error);
    const QString sequence = timeline ? timeline->uuid().toString() : QString();
    const int duration = timeline ? timeline->duration() : -1;
    const auto entries = timeline ? ActivityLog::entries() : QJsonArray();
    if (entries != m_entries || m_sequence != sequence || m_duration != duration) {
        m_entries = entries;
        m_sequence = sequence;
        m_duration = duration;
        m_proDirty = true;
        m_easyDirty = true;
    }
    if (pro && m_proDirty) {
        rebuildPro();
    } else if (easy && m_easyDirty) {
        rebuildEasy();
    } else if (easy && m_entries.isEmpty()) {
        m_easyEmpty->setText(i18n("Chưa có đợt sửa nào.\n\nKhi AI chỉnh dự án, đợt mới hiện ở đây để bạn xem lý do, giữ lại hoặc hoàn tác.") +
                             QStringLiteral("\n\n") + connectionText());
    }
}

void ActivityDock::rebuildPro()
{
    m_proDirty = false;
    // Follow the newest edit, unless the user explicitly went back to an older one.
    const bool follow = m_history->indexOfTopLevelItem(m_history->currentItem()) <= 0;
    const QString selected = follow ? QString() : selectedId();
    const QSignalBlocker guard(m_history);
    const QJsonArray &entries = m_entries;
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

void ActivityDock::review(const QString &id, bool keep)
{
    if (busy() || id.isEmpty()) {
        return;
    }
    const bool ok = keep ? ActivityLog::keep(id) : ActivityLog::undo(id);
    if (ok && m_easyMode) {
        // After a decision, the card moves on to the next batch that still needs review.
        m_easyFocus.clear();
    }
    refresh();
    if (!ok) {
        QLabel *feedback = m_easyMode ? m_easyFeedback : m_feedback;
        feedback->setText(i18n("Không thể sửa đợt đã chọn. Kiểm tra lại lịch sử."));
        feedback->show();
    }
}

void ActivityDock::seek(const QString &id)
{
    if (busy() || id.isEmpty()) {
        return;
    }
    JsonRpc::RpcError error;
    const auto timeline = EditorReader::activeTimeline(error);
    if (!timeline) {
        return;
    }
    const auto entry = ActivityLog::status(id);
    if (canSeek(entry, timeline->uuid().toString(), timeline->duration())) {
        if (auto *monitor = pCore->getMonitor(Kdenlive::ProjectMonitor)) {
            monitor->requestSeek(entry.value(QLatin1String("start_f")).toInt());
        }
    }
}

void ActivityDock::buildEasy()
{
    m_iconOutline = tinted(QStringLiteral(":/contextcut/list-checks.svg"), Muted);
    m_iconReview = tinted(QStringLiteral(":/contextcut/check.svg"), Muted);
    m_iconKept = tinted(QStringLiteral(":/contextcut/check.svg"), Green);
    m_iconPending = tinted(QStringLiteral(":/contextcut/history.svg"), Amber);
    m_iconUndone = tinted(QStringLiteral(":/contextcut/undo-2.svg"), Neutral);

    m_easy = new QWidget(this);
    m_easy->setObjectName(QStringLiteral("contextcutEasyActivity"));
    auto *root = new QVBoxLayout(m_easy);
    root->setContentsMargins(0, 0, 0, 0);
    root->setSpacing(0);

    auto *header = new QWidget(m_easy);
    header->setObjectName(QStringLiteral("ccEasyHeader"));
    header->setAttribute(Qt::WA_StyledBackground);
    header->setStyleSheet(easyStyle());
    auto *top = new QHBoxLayout(header);
    top->setContentsMargins(16, 10, 12, 10);
    top->setSpacing(8);
    m_easyTitle = label(header, "ccEasyTitle", uiFont(15, QFont::DemiBold), false);
    m_easyTitle->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
    m_easyTitle->setMinimumWidth(0);
    m_easyOutline = pill(header, "ghost", m_iconOutline, i18n("Dàn ý"), 30);
    top->addWidget(m_easyTitle, 1);
    top->addWidget(m_easyOutline);
    root->addWidget(header);

    m_easyStack = new QStackedWidget(m_easy);
    root->addWidget(m_easyStack, 1);

    m_easyScroll = new QScrollArea(m_easyStack);
    m_easyScroll->setObjectName(QStringLiteral("ccEasyScroll"));
    m_easyScroll->setStyleSheet(easyStyle());
    m_easyScroll->setFrameShape(QFrame::NoFrame);
    m_easyScroll->setFocusPolicy(Qt::NoFocus);
    m_easyScroll->setWidgetResizable(true);
    m_easyScroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_easyScroll->viewport()->installEventFilter(this);
    auto *content = new QWidget;
    content->setObjectName(QStringLiteral("ccEasyContent"));
    content->setAttribute(Qt::WA_StyledBackground);
    auto *column = new QVBoxLayout(content);
    column->setContentsMargins(12, 2, 12, 12);
    column->setSpacing(0);

    m_easyCard = new EasyCard(content);
    m_easyCard->setObjectName(QStringLiteral("ccEasyCard"));
    m_easyCard->setAccessibleName(i18n("Đợt đang xem"));
    auto *card = new QVBoxLayout(m_easyCard);
    card->setContentsMargins(16, 14, 12, 12);
    card->setSpacing(4);
    m_easyCardTitle = label(m_easyCard, "ccEasyCardTitle", uiFont(15, QFont::DemiBold), true);
    m_easyCardMeta = label(m_easyCard, "ccEasyCardMeta", uiFont(12, QFont::Medium), true);
    m_easyCardReason = label(m_easyCard, "ccEasyCardReason", uiFont(13, QFont::Normal), true);
    m_easyCardOps = label(m_easyCard, "ccEasyCardOps", uiFont(12, QFont::Normal), true);
    m_easyFeedback = label(m_easyCard, "ccEasyFeedback", uiFont(12, QFont::Medium), true);
    card->addWidget(m_easyCardTitle);
    card->addWidget(m_easyCardMeta);
    card->addSpacing(8);
    card->addWidget(m_easyCardReason);
    card->addWidget(m_easyCardOps);
    card->addWidget(m_easyFeedback);
    card->addSpacing(10);
    auto *actions = new QHBoxLayout;
    actions->setSpacing(8);
    m_easySeek = pill(m_easyCard, "secondary", tinted(QStringLiteral(":/contextcut/focus.svg"), Text), i18n("Tới mốc"), 32);
    m_easySeek->setAccessibleName(i18n("Tới mốc"));
    m_easyUndo = pill(m_easyCard, "secondary", tinted(QStringLiteral(":/contextcut/undo-2.svg"), Text), i18n("Hoàn tác"), 32);
    m_easyUndo->setToolTip(i18n("Hoàn tác đúng một đợt nếu đó là bước cuối cùng."));
    m_easyKeep = pill(m_easyCard, "primary", tinted(QStringLiteral(":/contextcut/check.svg"), Qt::white), i18n("Giữ"), 32);
    m_easyKeep->setToolTip(i18n("Đánh dấu đã duyệt. Bạn vẫn có thể hoàn tác bằng Ctrl+Z."));
    actions->addWidget(m_easySeek);
    actions->addStretch();
    actions->addWidget(m_easyUndo);
    actions->addWidget(m_easyKeep);
    card->addLayout(actions);
    column->addWidget(m_easyCard);

    m_easyEmpty = label(content, "ccEasyEmpty", uiFont(13, QFont::Normal), true);
    m_easyEmpty->setAlignment(Qt::AlignCenter);
    m_easyEmpty->setContentsMargins(8, 24, 8, 24);
    column->addWidget(m_easyEmpty);

    column->addSpacing(20);
    m_easySection = label(content, "ccEasySection", uiFont(15, QFont::DemiBold), false);
    column->addWidget(m_easySection);
    column->addSpacing(6);
    m_easyRows = new QVBoxLayout;
    m_easyRows->setSpacing(0);
    column->addLayout(m_easyRows);
    column->addSpacing(10);
    auto *more = new QHBoxLayout;
    m_easyAllButton = pill(content, "secondary", tinted(QStringLiteral(":/contextcut/history.svg"), Text), i18n("Xem toàn bộ lịch sử"), 32);
    more->addWidget(m_easyAllButton);
    more->addStretch();
    column->addLayout(more);
    column->addStretch(1);
    m_easyScroll->setWidget(content);
    m_easyStack->addWidget(m_easyScroll);

    connect(m_easyOutline, &QPushButton::clicked, this, [this] { showEasyOutline(m_easyStack->currentWidget() != m_outline); });
    connect(m_easySeek, &QPushButton::clicked, this, [this] { seek(m_easyShown); });
    connect(m_easyUndo, &QPushButton::clicked, this, [this] { review(m_easyShown, false); });
    connect(m_easyKeep, &QPushButton::clicked, this, [this] { review(m_easyShown, true); });
    connect(m_easyAllButton, &QPushButton::clicked, this, [this] {
        m_easyAll = !m_easyAll;
        rebuildEasy();
        if (!m_easyAll) {
            m_easyScroll->verticalScrollBar()->setValue(0);
        }
    });
    QWidget::setTabOrder(m_easyOutline, m_easySeek);
    QWidget::setTabOrder(m_easySeek, m_easyUndo);
    QWidget::setTabOrder(m_easyUndo, m_easyKeep);
}

void ActivityDock::showEasyOutline(bool outline)
{
    m_easyStack->setCurrentWidget(outline ? m_outline : static_cast<QWidget *>(m_easyScroll));
    updateEasyHeader();
    refresh();
}

void ActivityDock::updateEasyHeader()
{
    const bool outline = m_easyStack->currentWidget() == m_outline;
    m_easyTitle->setText(outline ? i18n("Dàn ý") : i18n("Cần duyệt · %1", m_easyPending));
    m_easyOutline->setText(outline ? i18n("Duyệt") : i18n("Dàn ý"));
    m_easyOutline->setIcon(outline ? m_iconReview : m_iconOutline);
    m_easyOutline->setToolTip(outline ? i18n("Quay lại các đợt sửa cần duyệt") : i18n("Mở dàn ý của dự án"));
}

void ActivityDock::updateEasyCompact()
{
    if (!m_easyScroll) {
        return;
    }
    if (!m_easyCompact) {
        m_easySeekWidth = m_easySeek->sizeHint().width();
    }
    // Card margins (16 + 12) and page margins (12 + 12) around the action row.
    const int available = m_easyScroll->viewport()->width() - 52;
    const int needed = m_easySeekWidth + m_easyUndo->sizeHint().width() + m_easyKeep->sizeHint().width() + 16;
    const bool compact = needed > available;
    if (compact == m_easyCompact) {
        return;
    }
    m_easyCompact = compact;
    m_easySeek->setText(compact ? QString() : i18n("Tới mốc"));
    m_easySeek->setProperty("ccIconOnly", compact ? QStringLiteral("true") : QStringLiteral("false"));
    repolish(m_easySeek);
    if (compact) {
        m_easySeek->setFixedWidth(32);
    } else {
        m_easySeek->setMinimumWidth(0);
        m_easySeek->setMaximumWidth(QWIDGETSIZE_MAX);
    }
}

void ActivityDock::selectEasy(const QString &id)
{
    m_easyFocus = id == m_easyAuto ? QString() : id;
    rebuildEasy();
    m_easyScroll->verticalScrollBar()->setValue(0);
}

void ActivityDock::rebuildEasy()
{
    m_easyDirty = false;
    int pending = 0;
    int automatic = -1;
    int focus = -1;
    for (int i = 0; i < m_entries.size(); ++i) {
        const auto entry = m_entries.at(i).toObject();
        if (entry.value(QLatin1String("status")).toString() == QLatin1String("pending") && !entry.value(QLatin1String("historical")).toBool()) {
            ++pending;
            if (automatic < 0) {
                automatic = i;
            }
        }
        if (!m_easyFocus.isEmpty() && entry.value(QLatin1String("batch_id")).toString() == m_easyFocus) {
            focus = i;
        }
    }
    if (automatic < 0 && !m_entries.isEmpty()) {
        automatic = 0;
    }
    if (focus < 0) {
        m_easyFocus.clear();
        focus = automatic;
    }
    m_easyAuto = automatic >= 0 ? m_entries.at(automatic).toObject().value(QLatin1String("batch_id")).toString() : QString();
    if (m_easyFocus == m_easyAuto) {
        m_easyFocus.clear();
    }
    m_easyPending = pending;
    updateEasyHeader();

    QWidget *focused = QApplication::focusWidget();
    const bool keyboardInCard = focused && m_easyCard->isAncestorOf(focused);
    const bool keyboardInRows = focused && m_easyRowWidgets.contains(focused);

    const bool empty = m_entries.isEmpty();
    m_easyEmpty->setVisible(empty);
    m_easyCard->setVisible(!empty);
    if (empty) {
        m_easyShown.clear();
        m_easyEmpty->setText(i18n("Chưa có đợt sửa nào.\n\nKhi AI chỉnh dự án, đợt mới hiện ở đây để bạn xem lý do, giữ lại hoặc hoàn tác.") +
                             QStringLiteral("\n\n") + connectionText());
    } else {
        showEasyCard(focus);
    }

    for (QWidget *row : std::as_const(m_easyRowWidgets)) {
        row->hide();
        row->deleteLater(); // a row may be the sender of the click that triggered this rebuild
    }
    m_easyRowWidgets.clear();
    const int others = empty ? 0 : int(m_entries.size()) - 1;
    const int limit = m_easyAll ? others : qMin(others, 3);
    for (int i = 0; i < m_entries.size() && m_easyRowWidgets.size() < limit; ++i) {
        if (i == focus) {
            continue;
        }
        const auto entry = m_entries.at(i).toObject();
        const QString status = entry.value(QLatin1String("status")).toString();
        const bool live = status == QLatin1String("pending") && !entry.value(QLatin1String("historical")).toBool();
        const QIcon &icon = status == QLatin1String("kept") ? m_iconKept : status == QLatin1String("pending") ? m_iconPending : m_iconUndone;
        QString mark = markText(entry, m_sequence);
        if (mark.isEmpty()) {
            const QDateTime created = QDateTime::fromString(entry.value(QLatin1String("created_at")).toString(), Qt::ISODate);
            mark = created.isValid() ? created.toLocalTime().toString(QStringLiteral("HH:mm")) : QString();
        }
        auto *row = new EasyRow(icon, title(entry), mark, live, m_easyScroll->widget());
        const QString state = stateLabel(entry);
        row->setToolTip(state);
        row->setAccessibleName(title(entry) + QStringLiteral(", ") + state);
        const QString id = entry.value(QLatin1String("batch_id")).toString();
        connect(row, &QAbstractButton::clicked, this, [this, id] { selectEasy(id); });
        m_easyRows->addWidget(row);
        m_easyRowWidgets.append(row);
    }
    m_easySection->setVisible(others > 0);
    m_easySection->setText(m_easyAll ? i18n("Toàn bộ lịch sử · %1", others) : i18n("Trước đó"));
    m_easyAllButton->setVisible(others > 3 || m_easyAll);
    m_easyAllButton->setText(m_easyAll ? i18n("Thu gọn lịch sử") : i18n("Xem toàn bộ lịch sử"));

    // Keep keyboard users inside the panel when the control they were on disappears or is disabled.
    if ((keyboardInRows || (keyboardInCard && !focused->isEnabled())) && isVisible()) {
        for (QWidget *candidate : {static_cast<QWidget *>(m_easyKeep), static_cast<QWidget *>(m_easyUndo), static_cast<QWidget *>(m_easySeek),
                                   static_cast<QWidget *>(m_easyOutline)}) {
            if (candidate->isVisible() && candidate->isEnabled()) {
                candidate->setFocus(Qt::TabFocusReason);
                break;
            }
        }
    }
}

void ActivityDock::showEasyCard(int row)
{
    const auto entry = m_entries.at(row).toObject();
    m_easyShown = entry.value(QLatin1String("batch_id")).toString();
    const QString status = entry.value(QLatin1String("status")).toString();
    const bool historical = entry.value(QLatin1String("historical")).toBool();
    const bool undo = entry.value(QLatin1String("can_undo")).toBool();
    const bool keep = entry.value(QLatin1String("can_keep")).toBool();
    m_easyCard->setAccent(status == QLatin1String("pending") ? Amber : status == QLatin1String("kept") ? Green : Neutral);

    m_easyCardTitle->setText(title(entry));
    const QJsonArray operations = entry.value(QLatin1String("ops")).toArray();
    QStringList meta;
    const QString mark = markText(entry, m_sequence);
    if (!mark.isEmpty()) {
        meta << i18n("Tại %1", mark);
    }
    if (!operations.isEmpty()) {
        meta << i18n("%1 thao tác", operations.size());
    }
    if (status != QLatin1String("pending") || historical) {
        meta << stateLabel(entry);
    }
    m_easyCardMeta->setText(meta.join(QStringLiteral("  ·  ")));
    m_easyCardMeta->setVisible(!meta.isEmpty());

    const QString why = entry.value(QLatin1String("reason")).toString().trimmed();
    m_easyCardReason->setText(why);
    m_easyCardReason->setVisible(!why.isEmpty());
    QStringList lines;
    for (int i = 0; i < operations.size(); ++i) {
        const auto op = operations.at(i).toObject();
        QStringList parts{QString::number(i + 1) + QStringLiteral(". ") + actionName(op.value(QLatin1String("type")).toString())};
        const QString detail = op.value(QLatin1String("comment")).toString(op.value(QLatin1String("file")).toString());
        if (!detail.isEmpty()) {
            parts << detail;
        }
        const QString reason = op.value(QLatin1String("reason")).toString().trimmed();
        if (!reason.isEmpty() && reason != why) {
            parts << reason;
        }
        lines << parts.join(QStringLiteral(" · "));
    }
    m_easyCardOps->setText(lines.join(QLatin1Char('\n')));
    m_easyCardOps->setVisible(!lines.isEmpty());

    m_easyUndo->setEnabled(undo);
    m_easyKeep->setEnabled(keep);
    m_easySeek->setEnabled(canSeek(entry, m_sequence, m_duration));
    const int frame = entry.value(QLatin1String("start_f")).toInt(-1);
    m_easySeek->setToolTip(m_easySeek->isEnabled() ? i18n("Tới khung hình %1", frame) : i18n("Không có mốc hợp lệ trong sequence hiện tại."));
    QString hint;
    if (historical) {
        hint = i18n("Lịch sử từ phiên trước. Chỉ xem.");
    } else if (!undo && (keep || status == QLatin1String("kept"))) {
        hint = i18n("Chỉ có thể hoàn tác bước cuối cùng.");
    }
    m_easyFeedback->setText(hint);
    m_easyFeedback->setVisible(!hint.isEmpty());
    updateEasyCompact();
}

} // namespace ContextCut
