/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "workspacebar.h"
#include <KAcceleratorManager>

#include <KLocalizedString>
#include <QAbstractButton>
#include <QFontMetrics>
#include <QIcon>
#include <QList>
#include <QPaintEvent>
#include <QPainter>
#include <QResizeEvent>

namespace ContextCut {

namespace {

// Figma "28 / Dễ" palette.
constexpr QRgb kBarBg = 0xff16191e;
constexpr QRgb kTrack = 0xff0e1013;
constexpr QRgb kPrimary = 0xff107353;
constexpr QRgb kPrimaryHover = 0xff148a63;
constexpr QRgb kPrimaryDown = 0xff0d6146;
constexpr QRgb kSecondary = 0xff282e36;
constexpr QRgb kSecondaryHover = 0xff313843;
constexpr QRgb kSecondaryDown = 0xff22272e;
constexpr QRgb kGhost = 0xff20252b;
constexpr QRgb kGhostHover = 0xff2a3038;
constexpr QRgb kGhostDown = 0xff1a1e23;
constexpr QRgb kSegmentHover = 0xff1c2026;
constexpr QRgb kText = 0xffe8ebef;
constexpr QRgb kMuted = 0xff9ba3ae;
constexpr QRgb kMutedHover = 0xffc9ced6;
constexpr QRgb kSubtle = 0xff818c9b;
constexpr QRgb kChevron = 0xff5d6673;
constexpr QRgb kAccent = 0xff3ddc97;
constexpr QRgb kRailActive = 0xff1e2228;
constexpr QRgb kRailHover = 0xff1a1e23;
constexpr QRgb kOffline = 0xff6b7480;
constexpr QRgb kWhite = 0xffffffff;

// Bar geometry (logical px).
constexpr int kBarHeight = 56;
constexpr int kButtonTop = 12;
constexpr int kButton = 32;
constexpr int kMarginLeft = 20;
constexpr int kMarginRight = 24;
constexpr int kLogo = 24;
constexpr int kLogoGap = 9;
constexpr int kMiddleMin = 24;
constexpr int kMaxProjectName = 260;
constexpr int kSegmentBoxW = 136;
constexpr int kLastLevel = 4;

// Rail geometry.
constexpr int kRailWidth = 64;
constexpr int kRailTool = 56;
constexpr int kRailStride = 69;
constexpr int kRailTop = 16;
constexpr int kRailBottom = 18;
constexpr int kRailBottomGap = 14;

QFont uiFont(int pixelSize, QFont::Weight weight)
{
    QFont font;
    font.setFamilies({QStringLiteral("Be Vietnam Pro"), QStringLiteral("Segoe UI")});
    font.setPixelSize(pixelSize);
    font.setWeight(weight);
    font.setStyleStrategy(QFont::PreferAntialias);
    return font;
}

QString iconPath(const QString &name)
{
    return QStringLiteral(":/contextcut/%1.svg").arg(name);
}

/** One rendered (optionally tinted) SVG per widget; re-rendered only when size, DPR or colour change. */
class IconCache
{
public:
    const QPixmap &get(const QString &name, int size, qreal dpr, const QColor &tint)
    {
        const QRgb rgba = tint.isValid() ? tint.rgba() : 0;
        if (m_pixmap.isNull() || name != m_name || size != m_size || !qFuzzyCompare(dpr, m_dpr) || rgba != m_tint) {
            m_name = name;
            m_size = size;
            m_dpr = dpr;
            m_tint = rgba;
            m_pixmap = QIcon(iconPath(name)).pixmap(QSize(size, size), dpr);
            // Lucide SVGs draw with currentColor (black once rasterised): recolour the alpha mask.
            if (!m_pixmap.isNull() && tint.isValid()) {
                QPainter painter(&m_pixmap);
                painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
                painter.fillRect(QRectF(QPointF(0, 0), QSizeF(m_pixmap.size())), tint);
            }
        }
        return m_pixmap;
    }

private:
    QString m_name;
    int m_size{0};
    qreal m_dpr{0};
    QRgb m_tint{0};
    QPixmap m_pixmap;
};

void drawIcon(QPainter &painter, IconCache &cache, const QString &name, int size, const QPointF &topLeft, const QColor &tint, qreal dpr)
{
    const QPixmap &pixmap = cache.get(name, size, dpr, tint);
    if (!pixmap.isNull()) {
        painter.drawPixmap(topLeft, pixmap);
    }
}

void drawFocusRing(QPainter &painter, const QRectF &rect, qreal radius)
{
    painter.save();
    painter.setBrush(Qt::NoBrush);
    painter.setPen(QPen(QColor(kAccent), 1.5));
    painter.drawRoundedRect(rect.adjusted(0.75, 0.75, -0.75, -0.75), radius - 0.75, radius - 0.75);
    painter.restore();
}

} // namespace

namespace detail {

/** Pill shaped button painted by hand so Kdenlive's style and style sheets never reach it. */
class PillButton final : public QAbstractButton
{
public:
    enum class Role { Primary, Secondary, Icon, Segment, Crumb };

    PillButton(Role role, const QString &icon, const QString &text, QWidget *parent)
        : QAbstractButton(parent)
        , m_role(role)
        , m_icon(icon)
    {
        // Our custom paint draws glyphs literally. KDE must not inject menu mnemonics.
        KAcceleratorManager::setNoAccel(this);
        setText(text);
        setFocusPolicy(Qt::TabFocus); // clicks must not steal focus from the timeline shortcuts
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
        setFont(uiFont(13, QFont::DemiBold));
        if (role == Role::Segment) {
            setCheckable(true);
        }
    }

    void setCompact(bool compact)
    {
        if (m_compact == compact) {
            return;
        }
        m_compact = compact;
        updateGeometry();
        update();
    }

    void setDot(const QColor &color)
    {
        m_dot = color;
        update();
    }

    int fullWidth() const
    {
        const QFontMetrics metrics(font());
        switch (m_role) {
        case Role::Icon:
            return kButton;
        case Role::Segment:
            return 65;
        case Role::Crumb:
            return 10 + qMin(metrics.horizontalAdvance(text()), kMaxProjectName) + 6 + 16 + 8;
        case Role::Primary:
        case Role::Secondary:
            break;
        }
        return 16 + 17 + 7 + metrics.horizontalAdvance(text()) + 16;
    }

    QSize sizeHint() const override
    {
        if (m_role == Role::Segment) {
            return {fullWidth(), 26};
        }
        return {m_compact ? kButton : fullWidth(), kButton};
    }

protected:
    // Checked state is owned by WorkspaceBar (setEasy); a click only reports the action.
    void nextCheckState() override {}

    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const bool hover = underMouse() && isEnabled();
        const bool down = isDown();
        QColor background(Qt::transparent);
        QColor foreground(kText);
        switch (m_role) {
        case Role::Primary:
            background = QColor(down ? kPrimaryDown : hover ? kPrimaryHover : kPrimary);
            foreground = QColor(kWhite);
            break;
        case Role::Secondary:
            background = QColor(down ? kSecondaryDown : hover ? kSecondaryHover : kSecondary);
            break;
        case Role::Icon:
            background = QColor(down ? kGhostDown : hover ? kGhostHover : kGhost);
            break;
        case Role::Segment:
            if (isChecked()) {
                background = QColor(hover ? kPrimaryHover : kPrimary);
                foreground = QColor(kWhite);
            } else {
                background = hover ? QColor(kSegmentHover) : QColor(Qt::transparent);
                foreground = QColor(hover ? kMutedHover : kMuted);
            }
            break;
        case Role::Crumb:
            background = down ? QColor(kGhostDown) : hover ? QColor(kGhost) : QColor(Qt::transparent);
            break;
        }

        const QRectF bounds(rect());
        const qreal radius = bounds.height() / 2.0;
        if (background.alpha() > 0) {
            painter.setPen(Qt::NoPen);
            painter.setBrush(background);
            painter.drawRoundedRect(bounds, radius, radius);
        }

        if (!isEnabled()) {
            painter.setOpacity(0.38);
        }
        const qreal dpr = devicePixelRatioF();
        const int h = height();
        painter.setFont(font());
        painter.setPen(foreground);
        const QFontMetrics metrics(font());

        if (m_role == Role::Segment) {
            painter.drawText(rect(), Qt::AlignCenter, text());
        } else if (m_role == Role::Crumb) {
            if (m_compact) {
                drawIcon(painter, m_cache, m_icon, 16, QPointF((width() - 16) / 2.0, (h - 16) / 2.0), foreground, dpr);
            } else {
                const QString name = metrics.elidedText(text(), Qt::ElideRight, kMaxProjectName);
                const int textWidth = metrics.horizontalAdvance(name);
                painter.drawText(QRect(10, 0, textWidth + 1, h), Qt::AlignLeft | Qt::AlignVCenter, name);
                drawIcon(painter, m_cache, m_icon, 16, QPointF(10 + textWidth + 6, (h - 16) / 2.0), QColor(kSubtle), dpr);
            }
        } else {
            const int iconSize = m_role == Role::Icon ? 18 : 17;
            if (m_role == Role::Icon || m_compact) {
                drawIcon(painter, m_cache, m_icon, iconSize, QPointF((width() - iconSize) / 2.0, (h - iconSize) / 2.0), foreground, dpr);
            } else {
                const int textWidth = metrics.horizontalAdvance(text());
                const qreal x = (width() - (iconSize + 7 + textWidth)) / 2.0;
                drawIcon(painter, m_cache, m_icon, iconSize, QPointF(x, (h - iconSize) / 2.0), foreground, dpr);
                painter.drawText(QRectF(x + iconSize + 7, 0, textWidth + 1, h), Qt::AlignLeft | Qt::AlignVCenter, text());
            }
        }
        painter.setOpacity(1.0);

        if (m_dot.isValid()) {
            painter.setPen(Qt::NoPen);
            painter.setBrush(m_dot);
            painter.drawEllipse(QRectF(width() - 8, 4, 6, 6));
        }
        if (hasFocus()) {
            drawFocusRing(painter, bounds, radius);
        }
    }

private:
    Role m_role;
    QString m_icon;
    bool m_compact{false};
    QColor m_dot;
    IconCache m_cache;
};

/** Dark track behind the Dễ / Pro segments. */
class SegmentBox final : public QWidget
{
public:
    explicit SegmentBox(QWidget *parent)
        : QWidget(parent)
    {
        setObjectName(QStringLiteral("contextcut-workspace-mode"));
        setAccessibleName(i18n("Chế độ giao diện"));
        setFixedSize(kSegmentBoxW, kButton);
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(kTrack));
        painter.drawRoundedRect(QRectF(rect()), height() / 2.0, height() / 2.0);
    }
};

/** Rail tool: icon over a short label, active state is a soft pill plus a green edge marker. */
class RailButton final : public QAbstractButton
{
public:
    RailButton(const QString &key, const QString &icon, const QString &label, const QString &tip, bool proOnly, QWidget *parent)
        : QAbstractButton(parent)
        , key(key)
        , proOnly(proOnly)
        , m_icon(icon)
    {
        setObjectName(QStringLiteral("contextcut-tool-%1").arg(key));
        KAcceleratorManager::setNoAccel(this);
        setText(label);
        setAccessibleName(label);
        setToolTip(tip);
        setCheckable(true);
        setFixedSize(kRailWidth, kRailTool);
        setFocusPolicy(Qt::TabFocus);
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
        setFont(uiFont(11, QFont::Medium));
    }

    const QString key;
    const bool proOnly;

protected:
    void nextCheckState() override {}

    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const bool active = isChecked();
        const bool hover = underMouse() && isEnabled();
        const QRectF pill(8, 0, 48, kRailTool);
        if (active || hover || isDown()) {
            painter.setPen(Qt::NoPen);
            painter.setBrush(QColor(active ? kRailActive : kRailHover));
            painter.drawRoundedRect(pill, 24, 24);
        }
        if (active) {
            painter.setPen(Qt::NoPen);
            painter.setBrush(QColor(kAccent));
            painter.drawRoundedRect(QRectF(0, 16, 2, 24), 1, 1);
        }
        if (!isEnabled()) {
            painter.setOpacity(0.38);
        }
        const QColor foreground(active || hover ? kText : kMuted);
        drawIcon(painter, m_cache, m_icon, 20, QPointF(22, 8), foreground, devicePixelRatioF());
        painter.setFont(font());
        painter.setPen(foreground);
        painter.drawText(QRect(0, 34, kRailWidth, 16), Qt::AlignHCenter | Qt::AlignVCenter, text());
        painter.setOpacity(1.0);
        if (hasFocus()) {
            drawFocusRing(painter, pill, 24);
        }
    }

private:
    QString m_icon;
    IconCache m_cache;
};

/** Left quick-tool column (Figma node 20:45). */
class Rail final : public QWidget
{
public:
    explicit Rail(QWidget *parent)
        : QWidget(parent)
    {
        setObjectName(QStringLiteral("contextcut-rail"));
        setAccessibleName(i18n("Công cụ nhanh"));
        setFixedWidth(kRailWidth);
        setSizePolicy(QSizePolicy::Fixed, QSizePolicy::Expanding);

        const struct
        {
            const char *key;
            const char *icon;
            QString label;
            QString tip;
            bool proOnly;
        } specs[] = {
            {"media", "clapperboard", i18n("Tư liệu"), i18n("Video và âm thanh của dự án"), false},
            {"subtitles", "captions-1", i18n("Phụ đề"), i18n("Phụ đề"), false},
            {"pov", "layers", i18n("Góc quay"), i18n("Góc quay của bạn bè"), false},
            {"title", "type", i18n("Chữ"), i18n("Chữ và tiêu đề"), false},
            {"sound", "audio-lines", i18n("Âm thanh"), i18n("Âm thanh, nhạc và hiệu ứng âm"), false},
            {"effects", "wand-sparkles", i18n("Hiệu ứng"), i18n("Hiệu ứng hình"), true},
            {"color", "palette", i18n("Màu"), i18n("Chỉnh màu"), true},
        };
        for (const auto &spec : specs) {
            tools.append(new RailButton(QLatin1String(spec.key), QLatin1String(spec.icon), spec.label, spec.tip, spec.proOnly, this));
        }

        help = new PillButton(PillButton::Role::Icon, QStringLiteral("circle-help"), i18n("Trợ giúp"), this);
        help->setObjectName(QStringLiteral("contextcut-action-help"));
        help->setAccessibleName(i18n("Trợ giúp"));
        help->setToolTip(i18n("Trợ giúp"));
        help->resize(kButton, kButton);

        settings = new PillButton(PillButton::Role::Icon, QStringLiteral("settings"), i18n("Cài đặt"), this);
        settings->setObjectName(QStringLiteral("contextcut-action-settings"));
        settings->setAccessibleName(i18n("Cài đặt"));
        settings->resize(kButton, kButton);
    }

    void relayout()
    {
        int y = kRailTop;
        for (RailButton *tool : std::as_const(tools)) {
            if (!tool->isHidden()) {
                tool->move(0, y);
                y += kRailStride;
            }
        }
        const int settingsY = qMax(y, height() - kRailBottom - kButton);
        settings->move((kRailWidth - kButton) / 2, settingsY);
        help->move((kRailWidth - kButton) / 2, settingsY - kRailBottomGap - kButton);
    }

    QSize sizeHint() const override { return minimumSizeHint(); }

    QSize minimumSizeHint() const override
    {
        int visible = 0;
        for (const RailButton *tool : tools) {
            visible += tool->isHidden() ? 0 : 1;
        }
        const int toolsHeight = kRailTop + qMax(0, visible * kRailStride - (kRailStride - kRailTool));
        return {kRailWidth, toolsHeight + 2 * kRailBottomGap + 2 * kButton + kRailBottom};
    }

    QList<RailButton *> tools;
    PillButton *help;
    PillButton *settings;

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.fillRect(rect(), QColor(kBarBg));
    }

    void resizeEvent(QResizeEvent *event) override
    {
        QWidget::resizeEvent(event);
        relayout();
    }
};

} // namespace detail

using detail::PillButton;
using detail::Rail;
using detail::RailButton;

WorkspaceBar::WorkspaceBar(QWidget *parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("contextcut-workspacebar"));
    setAccessibleName(i18n("Thanh dự án"));
    setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
    setFixedHeight(kBarHeight);

    const auto makeButton = [this](PillButton::Role role, const char *key, const char *icon, const QString &label, const QString &tip) {
        auto *button = new PillButton(role, QLatin1String(icon), label, this);
        const QString action = QLatin1String(key);
        button->setObjectName(QStringLiteral("contextcut-action-%1").arg(action));
        button->setAccessibleName(label);
        button->setToolTip(tip);
        connect(button, &QAbstractButton::clicked, this, [this, action]() { trigger(action); });
        return button;
    };

    m_crumb = makeButton(PillButton::Role::Crumb, "project_settings", "chevron-down", QString(), QString());
    m_crumb->setAccessibleName(i18n("Cài đặt dự án"));

    m_mode = new detail::SegmentBox(this);
    m_easyButton = new PillButton(PillButton::Role::Segment, QString(), i18n("Dễ"), m_mode);
    m_proButton = new PillButton(PillButton::Role::Segment, QString(), i18n("Pro"), m_mode);
    m_easyButton->setGeometry(3, 3, 65, 26);
    m_proButton->setGeometry(69, 3, 64, 26);
    const struct
    {
        PillButton *button;
        const char *key;
        QString name;
        QString tip;
    } modes[] = {
        {m_easyButton, "easy", i18n("Chế độ Dễ"), i18n("Chế độ Dễ: chỉ những công cụ hay dùng")},
        {m_proButton, "pro", i18n("Chế độ Pro"), i18n("Chế độ Pro: đầy đủ công cụ của trình dựng")},
    };
    for (const auto &mode : modes) {
        const QString action = QLatin1String(mode.key);
        mode.button->setObjectName(QStringLiteral("contextcut-action-%1").arg(action));
        mode.button->setAccessibleName(mode.name);
        mode.button->setToolTip(mode.tip);
        connect(mode.button, &QAbstractButton::clicked, this, [this, action]() { trigger(action); });
    }

    m_undo = makeButton(PillButton::Role::Icon, "undo", "undo-2", i18n("Hoàn tác"), i18n("Hoàn tác (Ctrl+Z)"));
    m_redo = makeButton(PillButton::Role::Icon, "redo", "redo-2", i18n("Làm lại"), i18n("Làm lại (Ctrl+Shift+Z)"));
    m_import = makeButton(PillButton::Role::Secondary, "add_clip", "folder-input", i18n("Nhập video"), i18n("Nhập video vào dự án"));
    m_subtitles = makeButton(PillButton::Role::Secondary, "audio_recognition", "captions", i18n("Phụ đề tự động"),
                             i18n("Tạo phụ đề tự động từ lời nói"));
    m_render = makeButton(PillButton::Role::Primary, "project_render", "upload", i18n("Xuất video"), i18n("Xuất video thành file"));

    setProjectName(QString());
    setEasy(true);
    setUndoEnabled(false, false);
}

WorkspaceBar::~WorkspaceBar() = default;

void WorkspaceBar::trigger(const QString &key)
{
    if (onAction) {
        // Copy first: the handler may replace onAction or delete widgets.
        const auto handler = onAction;
        handler(key);
    }
}

void WorkspaceBar::setEasy(bool easy)
{
    m_easy = easy;
    m_easyButton->setChecked(easy);
    m_proButton->setChecked(!easy);
    syncRail();
}

void WorkspaceBar::setProjectName(const QString &name)
{
    m_projectName = name.trimmed().isEmpty() ? i18n("Chưa đặt tên") : name.trimmed();
    m_crumb->setText(m_projectName);
    m_crumb->setAccessibleDescription(m_projectName);
    m_crumb->setToolTip(i18n("Cài đặt dự án: %1", m_projectName));
    updateGeometry();
    relayout();
}

void WorkspaceBar::setConnected(bool connected)
{
    m_connected = connected;
    syncRail();
}

void WorkspaceBar::setUndoEnabled(bool undo, bool redo)
{
    m_undo->setEnabled(undo);
    m_redo->setEnabled(redo);
}

void WorkspaceBar::setActiveTool(const QString &key)
{
    m_activeTool = key;
    syncRail();
}

QWidget *WorkspaceBar::createRail(QWidget *parent)
{
    auto *rail = new Rail(parent);
    for (RailButton *tool : std::as_const(rail->tools)) {
        const QString action = tool->key;
        connect(tool, &QAbstractButton::clicked, this, [this, action]() { trigger(action); });
    }
    connect(rail->help, &QAbstractButton::clicked, this, [this]() { trigger(QStringLiteral("help")); });
    connect(rail->settings, &QAbstractButton::clicked, this, [this]() { trigger(QStringLiteral("settings")); });
    m_rail = rail;
    syncRail();
    return rail;
}

void WorkspaceBar::syncRail()
{
    auto *rail = static_cast<Rail *>(m_rail.data());
    if (!rail) {
        return;
    }
    for (RailButton *tool : std::as_const(rail->tools)) {
        tool->setChecked(tool->key == m_activeTool);
        tool->setVisible(!tool->proOnly || !m_easy);
    }
    const QString status = m_connected ? i18n("AI đã kết nối") : i18n("AI chưa kết nối");
    rail->settings->setDot(QColor(m_connected ? kAccent : kOffline));
    rail->settings->setToolTip(i18n("Cài đặt (%1)", status));
    rail->settings->setAccessibleDescription(status);
    rail->updateGeometry();
    rail->relayout();
}

WorkspaceBar::Plan WorkspaceBar::plan(int level, int width) const
{
    // Level 0: full. 1: hide "Dự án" and the project name. 2: icon-only secondary actions.
    // 3: icon-only export. 4: hide the brand word too.
    Plan p;
    p.brand = level < 4;
    p.crumbFull = level == 0;
    p.secondaryCompact = level >= 2;
    p.primaryCompact = level >= 3;

    int x = kMarginLeft + kLogo;
    if (p.brand) {
        x += kLogoGap + QFontMetrics(uiFont(15, QFont::DemiBold)).horizontalAdvance(QStringLiteral("ContextCut"));
    }
    if (p.crumbFull) {
        p.mutedX = x + 24;
        p.chevronX = p.mutedX + QFontMetrics(uiFont(13, QFont::Medium)).horizontalAdvance(i18n("Dự án")) + 8;
        x = p.chevronX + 16 + 6;
    } else {
        x += p.brand ? 16 : 12;
    }
    const int crumbWidth = p.crumbFull ? m_crumb->fullWidth() : kButton;
    p.crumb = QRect(x, kButtonTop, crumbWidth, kButton);
    x += crumbWidth + 32;
    p.segment = QRect(x, kButtonTop, kSegmentBoxW, kButton);
    x += kSegmentBoxW + 24;
    p.undo = QRect(x, kButtonTop, kButton, kButton);
    x += kButton + 6;
    p.redo = QRect(x, kButtonTop, kButton, kButton);
    x += kButton;

    const int importWidth = p.secondaryCompact ? kButton : m_import->fullWidth();
    const int subtitlesWidth = p.secondaryCompact ? kButton : m_subtitles->fullWidth();
    const int renderWidth = p.primaryCompact ? kButton : m_render->fullWidth();
    const int renderGap = p.secondaryCompact ? 16 : 40;
    p.required = x + kMiddleMin + importWidth + 6 + subtitlesWidth + renderGap + renderWidth + kMarginRight;

    // Below the minimum the right group is clipped instead of drawn over the left one.
    int right = qMax(width, p.required) - kMarginRight;
    p.render = QRect(right - renderWidth, kButtonTop, renderWidth, kButton);
    right -= renderWidth + renderGap;
    p.subtitles = QRect(right - subtitlesWidth, kButtonTop, subtitlesWidth, kButton);
    right -= subtitlesWidth + 6;
    p.import = QRect(right - importWidth, kButtonTop, importWidth, kButton);
    return p;
}

void WorkspaceBar::relayout()
{
    int level = 0;
    while (level < kLastLevel && plan(level, width()).required > width()) {
        ++level;
    }
    m_plan = plan(level, width());
    m_crumb->setCompact(!m_plan.crumbFull);
    m_import->setCompact(m_plan.secondaryCompact);
    m_subtitles->setCompact(m_plan.secondaryCompact);
    m_render->setCompact(m_plan.primaryCompact);
    m_crumb->setGeometry(m_plan.crumb);
    m_mode->setGeometry(m_plan.segment);
    m_undo->setGeometry(m_plan.undo);
    m_redo->setGeometry(m_plan.redo);
    m_import->setGeometry(m_plan.import);
    m_subtitles->setGeometry(m_plan.subtitles);
    m_render->setGeometry(m_plan.render);
    update();
}

QSize WorkspaceBar::sizeHint() const
{
    return {plan(0, 0).required, kBarHeight};
}

QSize WorkspaceBar::minimumSizeHint() const
{
    return {plan(kLastLevel, 0).required, kBarHeight};
}

void WorkspaceBar::resizeEvent(QResizeEvent *event)
{
    QWidget::resizeEvent(event);
    relayout();
}

void WorkspaceBar::paintEvent(QPaintEvent *)
{
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing);
    painter.fillRect(rect(), QColor(kBarBg));

    // The logo keeps its own green; no tint.
    static const QIcon logoIcon(iconPath(QStringLiteral("logo")));
    const QPixmap logo = logoIcon.pixmap(QSize(kLogo, kLogo), devicePixelRatioF());
    if (!logo.isNull()) {
        painter.drawPixmap(QPointF(kMarginLeft, (kBarHeight - kLogo) / 2.0), logo);
    }

    const int brandX = kMarginLeft + kLogo + kLogoGap;
    if (m_plan.brand) {
        painter.setFont(uiFont(15, QFont::DemiBold));
        painter.setPen(QColor(kText));
        painter.drawText(QRect(brandX, 0, qMax(0, m_plan.crumb.left() - brandX), kBarHeight), Qt::AlignLeft | Qt::AlignVCenter,
                         QStringLiteral("ContextCut"));
    }
    if (m_plan.crumbFull) {
        painter.setFont(uiFont(13, QFont::Medium));
        painter.setPen(QColor(kSubtle));
        painter.drawText(QRect(m_plan.mutedX, 0, m_plan.chevronX - m_plan.mutedX, kBarHeight), Qt::AlignLeft | Qt::AlignVCenter, i18n("Dự án"));
        static IconCache chevron;
        drawIcon(painter, chevron, QStringLiteral("chevron-right"), 16, QPointF(m_plan.chevronX, (kBarHeight - 16) / 2.0), QColor(kChevron), devicePixelRatioF());
    }
}

} // namespace ContextCut
