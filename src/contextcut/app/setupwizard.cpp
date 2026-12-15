/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "setupwizard.h"
#include "setupbackend.h"

#include <KAcceleratorManager>
#include <KLocalizedString>

#include <QAbstractButton>
#include <QAction>
#include <QComboBox>
#include <QFontDatabase>
#include <QFontMetrics>
#include <QFormLayout>
#include <QFrame>
#include <QGridLayout>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonValue>
#include <QKeyEvent>
#include <QLabel>
#include <QMenu>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPlainTextEdit>
#include <QScreen>
#include <QScrollArea>
#include <QScrollBar>
#include <QSet>
#include <QStyle>
#include <QTextOption>
#include <QVBoxLayout>

#include <functional>
#include <utility>

namespace ContextCut {

namespace {

// Figma "08 / Lần đầu sử dụng" palette.
constexpr QRgb kPanel = 0xff1b1e23;
constexpr QRgb kField = 0xff131519;
constexpr QRgb kText = 0xffeff2f4;
constexpr QRgb kMuted = 0xffa7b1bb;
constexpr QRgb kAccent = 0xff3ddc97;
constexpr QRgb kWarn = 0xfff5ba55;
constexpr QRgb kTrack = 0xff30363e;
constexpr QRgb kKnobOn = 0xff0b211b;
constexpr QRgb kPrimary = 0xff107353;
constexpr QRgb kPrimaryHover = 0xff148a63;
constexpr QRgb kPrimaryDown = 0xff0d6146;
constexpr QRgb kSecondary = 0xff272e36;
constexpr QRgb kSecondaryHover = 0xff313843;
constexpr QRgb kSecondaryDown = 0xff22272e;
constexpr QRgb kGhost = 0xff24292f;
constexpr QRgb kGhostHover = 0xff2c323a;
constexpr QRgb kGhostDown = 0xff1e2227;
constexpr QRgb kWhite = 0xffffffff;

// Panel geometry (logical px).
constexpr int kPanelWidth = 496;
constexpr int kPanelHeight = 824;
constexpr int kMinHeight = 650;
constexpr int kMinWidth = 360;
constexpr int kMaxWidth = 680;
constexpr int kMargin = 24;
constexpr int kFooterButton = 38;

QString asset(const char *name)
{
    return QStringLiteral(":/contextcut/setup/%1").arg(QLatin1String(name));
}

QString svg(const char *name)
{
    return QStringLiteral(":/contextcut/setup/%1.svg").arg(QLatin1String(name));
}

void preloadFonts()
{
    // The workspace loads the same files later; skip families that are already known.
    static bool done = false;
    if (done) {
        return;
    }
    done = true;
    if (!QFontDatabase::hasFamily(QStringLiteral("Be Vietnam Pro"))) {
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/BeVietnamPro-Medium.ttf"));
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/BeVietnamPro-SemiBold.ttf"));
    }
    if (!QFontDatabase::hasFamily(QStringLiteral("JetBrains Mono"))) {
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/JetBrainsMono.ttf"));
    }
}

QFont uiFont(int pixelSize, QFont::Weight weight)
{
    QFont font;
    font.setFamilies({QStringLiteral("Be Vietnam Pro"), QStringLiteral("Segoe UI")});
    font.setPixelSize(pixelSize);
    font.setWeight(weight);
    font.setStyleStrategy(QFont::PreferAntialias);
    return font;
}

QFont monoFont(int pixelSize)
{
    QFont font;
    font.setFamilies({QStringLiteral("JetBrains Mono"), QStringLiteral("Consolas"), QStringLiteral("Courier New")});
    font.setStyleHint(QFont::Monospace);
    font.setPixelSize(pixelSize);
    font.setWeight(QFont::Medium);
    font.setStyleStrategy(QFont::PreferAntialias);
    return font;
}

/** Tooltips auto-detect rich text: escape external strings and wrap them in our own markup. */
QString plainTip(const QString &text)
{
    if (text.isEmpty()) {
        return {};
    }
    return QStringLiteral("<p style=\"white-space:pre-wrap\">%1</p>").arg(text.toHtmlEscaped());
}

void setColor(QWidget *widget, QRgb color)
{
    QPalette palette = widget->palette();
    palette.setColor(QPalette::WindowText, QColor(color));
    palette.setColor(QPalette::Text, QColor(color));
    widget->setPalette(palette);
}

/** Every label is plain text: external strings are never interpreted as HTML. */
QLabel *makeLabel(const QString &text, const QFont &font, QRgb color, QWidget *parent, bool wrap = true)
{
    auto *label = new QLabel(parent);
    label->setTextFormat(Qt::PlainText);
    label->setText(text);
    label->setFont(font);
    label->setWordWrap(wrap);
    label->setTextInteractionFlags(Qt::NoTextInteraction);
    setColor(label, color);
    return label;
}

QString styleSheetText()
{
    // Scoped to this dialog by object name; nothing reaches Kdenlive's own widgets.
    return QStringLiteral(R"(
QDialog#ContextCutSetup { background-color: #1b1e23; }
#ContextCutSetup QScrollArea#ContextCutSetupScroll,
#ContextCutSetup QScrollArea#ContextCutSetupScroll > QWidget { background: transparent; border: none; }
#ContextCutSetup QFrame[ccRole="card"] { background-color: #131519; border: none; border-radius: 7px; }
#ContextCutSetup QFrame[ccRole="preview"] { background-color: #131519; border: none; border-radius: 8px; }
#ContextCutSetup QLabel[ccRole="value"] { background-color: #131519; color: #eff2f4; border: none; border-radius: 6px; padding: 0px 11px; }
#ContextCutSetup QComboBox {
    background-color: #131519; color: #eff2f4; border: 1px solid #131519; border-radius: 6px;
    padding: 0px 32px 0px 10px; min-height: 32px; max-height: 32px;
}
#ContextCutSetup QComboBox:hover { background-color: #171a1e; border-color: #171a1e; }
#ContextCutSetup QComboBox:focus { border-color: #3ddc97; }
#ContextCutSetup QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right; width: 16px; right: 10px; border: none;
}
#ContextCutSetup QComboBox::down-arrow { image: url(:/contextcut/setup/chevron-down.svg); width: 16px; height: 16px; }
#ContextCutSetup QComboBox QAbstractItemView {
    background-color: #131519; color: #eff2f4; border: 1px solid #30363e; outline: 0px; padding: 4px;
    selection-background-color: #24292f; selection-color: #eff2f4;
}
#ContextCutSetup QPlainTextEdit {
    background: transparent; color: #a7b1bb; border: none; padding: 0px;
    selection-background-color: #24292f; selection-color: #eff2f4;
}
#ContextCutSetup QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0px; }
#ContextCutSetup QScrollBar::handle:vertical { background-color: #30363e; border-radius: 4px; min-height: 32px; }
#ContextCutSetup QScrollBar::handle:vertical:hover { background-color: #3b434d; }
#ContextCutSetup QScrollBar::add-line:vertical, #ContextCutSetup QScrollBar::sub-line:vertical { height: 0px; border: none; }
#ContextCutSetup QScrollBar::add-page:vertical, #ContextCutSetup QScrollBar::sub-page:vertical { background: transparent; }
#ContextCutSetup QScrollBar:horizontal { background: transparent; height: 10px; margin: 0px 2px 2px 2px; }
#ContextCutSetup QScrollBar::handle:horizontal { background-color: #30363e; border-radius: 4px; min-width: 32px; }
#ContextCutSetup QScrollBar::add-line:horizontal, #ContextCutSetup QScrollBar::sub-line:horizontal { width: 0px; border: none; }
#ContextCutSetup QScrollBar::add-page:horizontal, #ContextCutSetup QScrollBar::sub-page:horizontal { background: transparent; }
QMenu#ContextCutSetupMenu { background-color: #24292f; color: #eff2f4; border: 1px solid #30363e; padding: 5px; }
QMenu#ContextCutSetupMenu::item { padding: 7px 16px; border-radius: 5px; background: transparent; }
QMenu#ContextCutSetupMenu::item:selected { background-color: #30363e; }
QMenu#ContextCutSetupMenu::item:disabled { color: #5d6673; }
)");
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

namespace setupui {

/** Pill button painted by hand (same approach as WorkspaceBar): text is elided, never clipped. */
class PillButton final : public QAbstractButton
{
public:
    enum class Role { Primary, Secondary, Icon };

    PillButton(Role role, QWidget *parent)
        : QAbstractButton(parent)
        , m_role(role)
    {
        KAcceleratorManager::setNoAccel(this);
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
        setFont(uiFont(13, QFont::DemiBold));
        if (role == Role::Icon) {
            setFixedSize(32, 32);
        } else {
            setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Fixed);
            setFixedHeight(kFooterButton);
        }
    }

    void setIconPath(const QString &path)
    {
        if (path == m_iconPath) {
            return;
        }
        m_iconPath = path;
        m_icon = path.isEmpty() ? QIcon() : QIcon(path);
        updateGeometry();
        update();
    }

    /** Text and accessible name together; '&' from external names stays literal. */
    void setLabel(const QString &text)
    {
        setText(text);
        setAccessibleName(text);
    }

    QSize sizeHint() const override
    {
        if (m_role == Role::Icon) {
            return {32, 32};
        }
        const QFontMetrics metrics(font());
        const int content = metrics.horizontalAdvance(text()) + (m_icon.isNull() ? 0 : 17 + 7);
        return {qMax(content + 36, m_role == Role::Primary ? 180 : 145), kFooterButton};
    }

    QSize minimumSizeHint() const override
    {
        if (m_role == Role::Icon) {
            return {32, 32};
        }
        return {m_role == Role::Primary ? 128 : 96, kFooterButton};
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const bool hover = underMouse() && isEnabled();
        const bool down = isDown();
        QColor background;
        QColor foreground;
        switch (m_role) {
        case Role::Primary:
            background = QColor(down ? kPrimaryDown : hover ? kPrimaryHover : kPrimary);
            foreground = QColor(kWhite);
            break;
        case Role::Secondary:
            background = QColor(down ? kSecondaryDown : hover ? kSecondaryHover : kSecondary);
            foreground = QColor(hover ? kText : kMuted);
            break;
        case Role::Icon:
            background = QColor(down ? kGhostDown : hover ? kGhostHover : kGhost);
            foreground = QColor(kText);
            break;
        }
        const QRectF bounds(rect());
        const qreal radius = bounds.height() / 2.0;
        painter.setPen(Qt::NoPen);
        painter.setBrush(background);
        painter.drawRoundedRect(bounds, radius, radius);

        if (!isEnabled()) {
            painter.setOpacity(0.45);
        }
        if (m_role == Role::Icon) {
            m_icon.paint(&painter, QRect((width() - 18) / 2, (height() - 18) / 2, 18, 18));
        } else {
            const QFontMetrics metrics(font());
            const int iconSpace = m_icon.isNull() ? 0 : 17 + 7;
            const int available = qMax(0, width() - 36 - iconSpace);
            const QString shown = metrics.elidedText(text(), Qt::ElideRight, available);
            const int textWidth = metrics.horizontalAdvance(shown);
            const int x = (width() - (iconSpace + textWidth)) / 2;
            if (!m_icon.isNull()) {
                m_icon.paint(&painter, QRect(x, (height() - 17) / 2, 17, 17));
            }
            painter.setFont(font());
            painter.setPen(foreground);
            painter.drawText(QRect(x + iconSpace, 0, textWidth + 1, height()), Qt::AlignLeft | Qt::AlignVCenter, shown);
        }
        painter.setOpacity(1.0);
        if (hasFocus()) {
            drawFocusRing(painter, bounds, radius);
        }
    }

private:
    Role m_role;
    QString m_iconPath;
    QIcon m_icon;
};

/** One SVG drawn at its own colours (assets are pre-coloured), or a hollow ring while pending. */
class IconWidget final : public QWidget
{
public:
    IconWidget(int size, QWidget *parent)
        : QWidget(parent)
    {
        setFixedSize(size, size);
        setAttribute(Qt::WA_TransparentForMouseEvents);
    }

    void setIcon(const QString &path)
    {
        m_ring = false;
        m_icon = QIcon(path);
        update();
    }

    void setRing()
    {
        m_ring = true;
        update();
    }

    void setDim(bool dim)
    {
        m_dim = dim;
        update();
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        if (m_ring) {
            painter.setPen(QPen(QColor(kTrack), 2));
            painter.setBrush(Qt::NoBrush);
            painter.drawEllipse(QRectF(rect()).adjusted(2, 2, -2, -2));
            return;
        }
        painter.setOpacity(m_dim ? 0.4 : 1.0);
        // QIcon picks the device pixel ratio from the painter, so high DPI stays sharp.
        m_icon.paint(&painter, rect());
    }

private:
    QIcon m_icon;
    bool m_ring{false};
    bool m_dim{false};
};

/** Welcome illustration: 16:9, cropped to fill, rounded 6 px; the scaled copy is cached per size. */
class Banner final : public QWidget
{
public:
    explicit Banner(QWidget *parent)
        : QWidget(parent)
        , m_source(asset("welcome.png"))
    {
        // Figma 10:54 uses the lower-left scene of a 2x2 sheet at 202.02% scale.
        m_source = m_source.copy(qRound(m_source.width() * 0.0025), qRound(m_source.height() * 0.5025),
                                 qRound(m_source.width() * 0.495), qRound(m_source.height() * 0.495));
        QSizePolicy policy(QSizePolicy::Preferred, QSizePolicy::Preferred);
        policy.setHeightForWidth(true);
        setSizePolicy(policy);
        setAttribute(Qt::WA_TransparentForMouseEvents);
    }

    bool hasHeightForWidth() const override { return true; }
    int heightForWidth(int width) const override { return width * 9 / 16; }
    QSize sizeHint() const override { return {448, 252}; }
    QSize minimumSizeHint() const override { return {160, 90}; }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        QPainterPath clip;
        clip.addRoundedRect(QRectF(rect()), 6, 6);
        painter.setClipPath(clip);
        if (m_source.isNull()) {
            painter.fillRect(rect(), QColor(kField));
            return;
        }
        const qreal dpr = devicePixelRatioF();
        const QSize device = (QSizeF(size()) * dpr).toSize();
        if (m_cache.isNull() || m_cacheSize != device) {
            const QImage scaled = m_source.scaled(device, Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
            const QRect crop((scaled.width() - device.width()) / 2, (scaled.height() - device.height()) / 2, device.width(), device.height());
            m_cache = QPixmap::fromImage(scaled.copy(crop));
            m_cache.setDevicePixelRatio(dpr);
            m_cacheSize = device;
        }
        painter.drawPixmap(QPointF(0, 0), m_cache);
    }

private:
    QImage m_source;
    QPixmap m_cache;
    QSize m_cacheSize;
};

/** 5 px progress track. */
class ThinBar final : public QWidget
{
public:
    explicit ThinBar(QWidget *parent)
        : QWidget(parent)
    {
        setFixedHeight(5);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        setAttribute(Qt::WA_TransparentForMouseEvents);
    }

    void setValue(int value)
    {
        value = qBound(0, value, 100);
        if (value != m_value) {
            m_value = value;
            update();
        }
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(kTrack));
        painter.drawRoundedRect(QRectF(rect()), 2.5, 2.5);
        if (m_value > 0) {
            painter.setBrush(QColor(kAccent));
            painter.drawRoundedRect(QRectF(0, 0, width() * m_value / 100.0, height()), 2.5, 2.5);
        }
    }

private:
    int m_value{0};
};

/** Single line, middle-elided plain text (paths); the full text goes to a plain tooltip. */
class ElidedLabel final : public QWidget
{
public:
    ElidedLabel(const QFont &font, QRgb color, QWidget *parent)
        : QWidget(parent)
        , m_color(color)
    {
        setFont(font);
        setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Fixed);
        setFixedHeight(QFontMetrics(font).height() + 2);
    }

    void setText(const QString &text)
    {
        if (text == m_text) {
            return;
        }
        m_text = text;
        setToolTip(plainTip(text));
        setAccessibleName(text);
        updateGeometry();
        update();
    }

    QSize sizeHint() const override { return {QFontMetrics(font()).horizontalAdvance(m_text) + 2, height()}; }
    QSize minimumSizeHint() const override { return {40, height()}; }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setFont(font());
        painter.setPen(QColor(m_color));
        const QString shown = QFontMetrics(font()).elidedText(m_text, Qt::ElideMiddle, width());
        painter.drawText(rect(), Qt::AlignLeft | Qt::AlignVCenter, shown);
    }

private:
    QString m_text;
    QRgb m_color;
};

/** 34x20 switch. The wizard owns the checked state; a locked switch stays on and ignores input. */
class Switch final : public QAbstractButton
{
public:
    explicit Switch(QWidget *parent)
        : QAbstractButton(parent)
    {
        setCheckable(true);
        setFixedSize(34, 20);
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
    }

    void setLocked(bool locked)
    {
        m_locked = locked;
        setFocusPolicy(locked ? Qt::NoFocus : Qt::StrongFocus);
        setCursor(locked ? Qt::ArrowCursor : Qt::PointingHandCursor);
        update();
    }

    bool locked() const { return m_locked; }

protected:
    void nextCheckState() override {}

    bool hitButton(const QPoint &pos) const override { return !m_locked && QAbstractButton::hitButton(pos); }

    void keyPressEvent(QKeyEvent *event) override
    {
        if (m_locked) {
            event->ignore();
            return;
        }
        QAbstractButton::keyPressEvent(event);
    }

    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        if (!isEnabled()) {
            painter.setOpacity(0.4);
        }
        const bool on = isChecked();
        painter.setPen(Qt::NoPen);
        QColor track(on ? kAccent : kTrack);
        if (!on && underMouse() && isEnabled() && !m_locked) {
            track = QColor(0xff3b434d);
        }
        painter.setBrush(track);
        painter.drawRoundedRect(QRectF(rect()), 10, 10);
        painter.setBrush(QColor(on ? kKnobOn : kMuted));
        painter.drawEllipse(QRectF(on ? 16 : 2, 2, 16, 16));
        painter.setOpacity(1.0);
        if (hasFocus()) {
            drawFocusRing(painter, QRectF(rect()), 10);
        }
    }

private:
    bool m_locked{false};
};

/** Rounded dark card with an info icon, a coloured title and a wrapped plain body. */
class InfoCard final : public QFrame
{
public:
    InfoCard(const QString &title, const QString &body, QRgb titleColor, QWidget *parent)
        : QFrame(parent)
    {
        setProperty("ccRole", QStringLiteral("card"));
        auto *grid = new QGridLayout(this);
        grid->setContentsMargins(15, 13, 16, 15);
        grid->setHorizontalSpacing(12);
        grid->setVerticalSpacing(5);
        auto *icon = new IconWidget(17, this);
        icon->setIcon(svg("info"));
        m_title = makeLabel(title, uiFont(13, QFont::DemiBold), titleColor, this);
        m_body = makeLabel(body, uiFont(13, QFont::Normal), kMuted, this);
        grid->addWidget(icon, 0, 0, Qt::AlignTop | Qt::AlignLeft);
        grid->addWidget(m_title, 0, 1);
        grid->addWidget(m_body, 1, 1);
        grid->setColumnStretch(1, 1);
    }

    void setBody(const QString &body) { m_body->setText(body); }

private:
    QLabel *m_title;
    QLabel *m_body;
};

/** Machine check line: status icon, title, detail from the backend, verdict on the right. */
class CheckRow final : public QWidget
{
public:
    CheckRow(const QString &title, const char *doneIcon, QWidget *parent)
        : QWidget(parent)
        , m_doneIcon(svg(doneIcon))
        , m_keepIcon(qstrcmp(doneIcon, "check") != 0)
    {
        setMinimumHeight(62);
        auto *row = new QHBoxLayout(this);
        row->setContentsMargins(3, 9, 5, 9);
        row->setSpacing(14);
        m_icon = new IconWidget(20, this);
        auto *texts = new QVBoxLayout;
        texts->setSpacing(3);
        m_title = makeLabel(title, uiFont(14, QFont::DemiBold), kText, this);
        m_detail = makeLabel(QString(), uiFont(12, QFont::Medium), kMuted, this);
        texts->addWidget(m_title);
        texts->addWidget(m_detail);
        m_status = makeLabel(QString(), uiFont(12, QFont::DemiBold), kMuted, this, false);
        m_status->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
        row->addWidget(m_icon, 0, Qt::AlignVCenter);
        row->addLayout(texts, 1);
        row->addWidget(m_status, 0, Qt::AlignVCenter);
        setPending(i18n("Chưa kiểm tra"));
    }

    void setPending(const QString &detail)
    {
        if (m_keepIcon) {
            m_icon->setIcon(m_doneIcon);
            m_icon->setDim(true);
        } else {
            m_icon->setRing();
        }
        m_detail->setText(detail);
        m_status->clear();
        m_status->hide();
        updateAccessible();
    }

    void setResult(const QString &value)
    {
        const QString detail = value.trimmed();
        if (detail.isEmpty()) {
            m_icon->setIcon(svg("info"));
            m_icon->setDim(false);
            m_detail->setText(i18n("Không có thông tin"));
            m_status->setText(i18n("Không rõ"));
            setColor(m_status, kWarn);
        } else {
            m_icon->setIcon(m_doneIcon);
            m_icon->setDim(false);
            m_detail->setText(detail);
            m_status->setText(i18n("Đạt"));
            setColor(m_status, kAccent);
        }
        m_status->show();
        updateAccessible();
    }

private:
    void updateAccessible()
    {
        setAccessibleName(m_title->text());
        setAccessibleDescription(m_status->text().isEmpty() ? m_detail->text() : m_detail->text() + QStringLiteral(", ") + m_status->text());
    }

    QString m_doneIcon;
    bool m_keepIcon;
    IconWidget *m_icon;
    QLabel *m_title;
    QLabel *m_detail;
    QLabel *m_status;
};

/** One proposed client change: client, target, state, switch. Clicking the row works like the switch. */
class ClientRow final : public QWidget
{
public:
    explicit ClientRow(QWidget *parent)
        : QWidget(parent)
    {
        auto *grid = new QGridLayout(this);
        grid->setContentsMargins(1, 7, 1, 7);
        grid->setHorizontalSpacing(12);
        grid->setVerticalSpacing(2);
        name = makeLabel(QString(), uiFont(13, QFont::Medium), kText, this);
        target = new ElidedLabel(monoFont(11), kMuted, this);
        status = makeLabel(QString(), uiFont(12, QFont::DemiBold), kMuted, this, false);
        status->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
        toggle = new Switch(this);
        grid->addWidget(name, 0, 0);
        grid->addWidget(target, 1, 0);
        grid->addWidget(status, 0, 1, 2, 1, Qt::AlignRight | Qt::AlignVCenter);
        grid->addWidget(toggle, 0, 2, 2, 1, Qt::AlignVCenter);
        grid->setColumnStretch(0, 1);
        QObject::connect(toggle, &QAbstractButton::clicked, this, [this]() {
            if (onToggle) {
                onToggle();
            }
        });
    }

    std::function<void()> onToggle;
    QLabel *name;
    ElidedLabel *target;
    QLabel *status;
    Switch *toggle;

protected:
    void mouseReleaseEvent(QMouseEvent *event) override
    {
        if (event->button() == Qt::LeftButton && rect().contains(event->position().toPoint()) && toggle->isEnabled() && !toggle->locked()
            && onToggle) {
            onToggle();
        }
        QWidget::mouseReleaseEvent(event);
    }
};

} // namespace setupui

using setupui::CheckRow;
using setupui::ClientRow;
using setupui::IconWidget;
using setupui::InfoCard;
using setupui::PillButton;

namespace {

QWidget *makePage(QWidget *parent, QVBoxLayout **layout)
{
    auto *page = new QWidget(parent);
    page->setAutoFillBackground(false);
    auto *box = new QVBoxLayout(page);
    box->setContentsMargins(kMargin, 10, kMargin, 18);
    box->setSpacing(0);
    *layout = box;
    page->hide();
    return page;
}

QLabel *makeFormLabel(const QString &text, QWidget *parent)
{
    QLabel *label = makeLabel(text, uiFont(13, QFont::Medium), kMuted, parent, false);
    label->setMinimumWidth(140);
    label->setMinimumHeight(34);
    label->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
    return label;
}

QLabel *makeValue(const QString &text, QWidget *parent)
{
    QLabel *value = makeLabel(text, uiFont(13, QFont::Medium), kText, parent, false);
    value->setProperty("ccRole", QStringLiteral("value"));
    value->setFixedHeight(34);
    value->setMinimumWidth(180);
    value->setAccessibleName(text);
    return value;
}

QComboBox *makeCombo(QWidget *parent)
{
    auto *combo = new QComboBox(parent);
    combo->setFont(uiFont(13, QFont::Medium));
    combo->setFixedHeight(34);
    combo->setMinimumWidth(180);
    combo->setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
    combo->setMinimumContentsLength(12);
    combo->setFocusPolicy(Qt::StrongFocus);
    combo->setCursor(Qt::PointingHandCursor);
    return combo;
}

} // namespace

SetupWizard::SetupWizard(SetupBackend *backend, bool easy, const QString &profile, QWidget *parent)
    : QDialog(parent)
    , m_backend(backend)
{
    preloadFonts();
    setObjectName(QStringLiteral("ContextCutSetup"));
    setWindowTitle(i18n("Thiết lập ContextCut"));
    setModal(true);
    setFont(uiFont(13, QFont::Medium));
    KAcceleratorManager::setNoAccel(this);

    QPalette palette = this->palette();
    palette.setColor(QPalette::Window, QColor(kPanel));
    palette.setColor(QPalette::WindowText, QColor(kText));
    palette.setColor(QPalette::Base, QColor(kField));
    palette.setColor(QPalette::Text, QColor(kText));
    palette.setColor(QPalette::Button, QColor(kSecondary));
    palette.setColor(QPalette::ButtonText, QColor(kText));
    palette.setColor(QPalette::Highlight, QColor(kGhost));
    palette.setColor(QPalette::HighlightedText, QColor(kText));
    palette.setColor(QPalette::ToolTipBase, QColor(kGhost));
    palette.setColor(QPalette::ToolTipText, QColor(kText));
    setPalette(palette);
    setStyleSheet(styleSheetText());

    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(0, 0, 0, 0);
    root->setSpacing(0);

    // Header: page icon, page title, options.
    auto *header = new QWidget(this);
    auto *headerLayout = new QHBoxLayout(header);
    headerLayout->setContentsMargins(25, 18, 19, 8);
    headerLayout->setSpacing(13);
    m_headerIcon = new IconWidget(22, header);
    m_headerTitle = makeLabel(QString(), uiFont(17, QFont::DemiBold), kText, header);
    m_more = new PillButton(PillButton::Role::Icon, header);
    m_more->setIconPath(svg("ellipsis"));
    m_more->setAccessibleName(i18n("Tuỳ chọn khác"));
    m_more->setToolTip(i18n("Tuỳ chọn khác"));
    headerLayout->addWidget(m_headerIcon, 0, Qt::AlignVCenter);
    headerLayout->addWidget(m_headerTitle, 1, Qt::AlignVCenter);
    headerLayout->addWidget(m_more, 0, Qt::AlignVCenter);
    root->addWidget(header);

    // Body: one page at a time, scrolls when the window is short.
    m_scroll = new QScrollArea(this);
    m_scroll->setObjectName(QStringLiteral("ContextCutSetupScroll"));
    m_scroll->setWidgetResizable(true);
    m_scroll->setFrameShape(QFrame::NoFrame);
    m_scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    m_scroll->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    m_scroll->viewport()->setAutoFillBackground(false);
    root->addWidget(m_scroll, 1);

    // Footer: fixed 38 px pills.
    auto *footer = new QWidget(this);
    auto *footerLayout = new QHBoxLayout(footer);
    footerLayout->setContentsMargins(19, 14, kMargin, 25);
    footerLayout->setSpacing(12);
    m_secondary = new PillButton(PillButton::Role::Secondary, footer);
    m_primary = new PillButton(PillButton::Role::Primary, footer);
    footerLayout->addWidget(m_secondary);
    footerLayout->addStretch(1);
    footerLayout->addWidget(m_primary);
    root->addWidget(footer);

    m_pages[int(Page::Welcome)] = buildWelcome(profile, easy);
    m_pages[int(Page::Check)] = buildCheck();
    m_pages[int(Page::Clients)] = buildClients();

    connect(m_more, &QAbstractButton::clicked, this, [this]() { showMenu(); });
    connect(m_primary, &QAbstractButton::clicked, this, [this]() { primaryClicked(); });
    connect(m_secondary, &QAbstractButton::clicked, this, [this]() { secondaryClicked(); });

    if (backend) {
        connect(backend, &SetupBackend::progress, this, [this](int percent, const QString &message) { onProgress(percent, message); });
        connect(backend, &SetupBackend::ready, this, [this](const QJsonObject &report) { onReady(report); });
        connect(backend, &SetupBackend::failure, this, [this](const QString &message) { onFailure(message); });
        connect(backend, &SetupBackend::applied, this,
                [this](const QString &id, bool ok, const QString &message) { onApplied(id, ok, message); });
    }

    // Size: the approved panel, shrunk to the screen; below 650 px the body scrolls.
    QScreen *screen = parent ? parent->screen() : QGuiApplication::primaryScreen();
    const QRect available = screen ? screen->availableGeometry() : QRect(0, 0, 1280, 800);
    const int maxHeight = qMax(320, available.height() - 48);
    const int maxWidth = qMax(280, available.width() - 16);
    setMinimumSize(qMin(kMinWidth, maxWidth), qMin(kMinHeight, maxHeight));
    setMaximumWidth(qMax(minimumWidth(), qMin(kMaxWidth, maxWidth)));
    resize(qMin(kPanelWidth, maxWidth), qMin(kPanelHeight, maxHeight));

    showPage(Page::Welcome);
}

SetupWizard::~SetupWizard()
{
    if (m_op != Op::None && m_backend) {
        m_op = Op::None;
        m_backend->cancel();
    }
}

bool SetupWizard::easy() const
{
    return m_mode->currentData().toBool();
}

QString SetupWizard::profile() const
{
    return m_profile->currentData().toString();
}

QWidget *SetupWizard::buildWelcome(const QString &profile, bool easy)
{
    QVBoxLayout *box = nullptr;
    QWidget *page = makePage(this, &box);

    box->addWidget(new setupui::Banner(page));
    box->addSpacing(26);
    box->addWidget(makeLabel(i18n("Dựng video cùng bạn bè"), uiFont(22, QFont::DemiBold), kText, page));
    box->addSpacing(26);

    auto *form = new QFormLayout;
    form->setContentsMargins(0, 0, 0, 0);
    form->setRowWrapPolicy(QFormLayout::WrapLongRows);
    form->setFieldGrowthPolicy(QFormLayout::AllNonFixedFieldsGrow);
    form->setLabelAlignment(Qt::AlignLeft | Qt::AlignVCenter);
    form->setFormAlignment(Qt::AlignLeft | Qt::AlignTop);
    form->setHorizontalSpacing(12);
    form->setVerticalSpacing(15);

    QLabel *language = makeValue(i18n("Tiếng Việt"), page);
    language->setToolTip(i18n("Ngôn ngữ cố định trong bản này"));

    m_mode = makeCombo(page);
    m_mode->addItem(i18n("Dễ"), true);
    m_mode->addItem(i18n("Pro"), false);
    m_mode->setCurrentIndex(easy ? 0 : 1);
    m_mode->setAccessibleName(i18n("Chế độ"));
    m_mode->setToolTip(i18n("Dễ: chỉ những công cụ hay dùng. Pro: đầy đủ công cụ của trình dựng."));

    m_profile = makeCombo(page);
    m_profile->addItem(i18n("YouTube 1080p60"), QStringLiteral("atsc_1080p_60"));
    m_profile->addItem(i18n("1080p 25 khung/giây"), QStringLiteral("atsc_1080p_25"));
    const QString current = profile.trimmed();
    int index = m_profile->findData(current);
    if (index < 0 && !current.isEmpty()) {
        m_profile->addItem(i18n("Giữ cấu hình hiện tại (%1)", current), current);
        index = m_profile->count() - 1;
    }
    m_profile->setCurrentIndex(qMax(0, index));
    m_profile->setAccessibleName(i18n("Dự án mặc định"));

    QLabel *shortcuts = makeValue(QStringLiteral("ContextCut"), page);
    shortcuts->setAccessibleName(i18n("Phím tắt: ContextCut"));

    form->addRow(makeFormLabel(i18n("Ngôn ngữ"), page), language);
    form->addRow(makeFormLabel(i18n("Chế độ"), page), m_mode);
    form->addRow(makeFormLabel(i18n("Dự án mặc định"), page), m_profile);
    form->addRow(makeFormLabel(i18n("Phím tắt"), page), shortcuts);
    box->addLayout(form);

    box->addSpacing(28);
    box->addWidget(new InfoCard(i18n("Lần đầu tiếp tục sẽ dùng mạng"),
                                i18n("ContextCut tải Python 3.11 và các thư viện AI để chuẩn bị dịch vụ. Mô hình nhận dạng chỉ tải khi "
                                     "bạn tạo phụ đề lần đầu."),
                                kWarn, page));
    box->addSpacing(16);
    box->addWidget(makeLabel(i18n("Bạn có thể thay đổi các lựa chọn trong Thiết lập."), uiFont(14, QFont::Normal), kMuted, page));
    box->addStretch(1);
    return page;
}

QWidget *SetupWizard::buildCheck()
{
    QVBoxLayout *box = nullptr;
    QWidget *page = makePage(this, &box);
    box->setContentsMargins(kMargin, 12, kMargin, 18);

    m_python = new CheckRow(i18n("Môi trường Python"), "check", page);
    m_gpu = new CheckRow(i18n("Tăng tốc đồ họa"), "check", page);
    m_encoder = new CheckRow(i18n("Xuất video"), "check", page);
    m_disk = new CheckRow(i18n("Ổ đĩa"), "hard-drive", page);
    box->addWidget(m_python);
    box->addSpacing(18);
    box->addWidget(m_gpu);
    box->addSpacing(18);
    box->addWidget(m_encoder);
    box->addSpacing(18);
    box->addWidget(m_disk);
    box->addSpacing(36);

    QFont sectionFont = uiFont(11, QFont::DemiBold);
    sectionFont.setLetterSpacing(QFont::AbsoluteSpacing, 0.4);
    box->addWidget(makeLabel(i18n("CHUẨN BỊ DỊCH VỤ AI"), sectionFont, kMuted, page));
    box->addSpacing(20);

    auto *line = new QHBoxLayout;
    line->setSpacing(12);
    m_progressMessage = makeLabel(i18n("Chưa bắt đầu"), uiFont(14, QFont::Medium), kText, page);
    m_progressPercent = makeLabel(QStringLiteral("0%"), monoFont(14), kAccent, page, false);
    m_progressPercent->setAlignment(Qt::AlignRight | Qt::AlignTop);
    m_progressPercent->setMinimumWidth(QFontMetrics(monoFont(14)).horizontalAdvance(QStringLiteral("100%")) + 2);
    line->addWidget(m_progressMessage, 1);
    line->addWidget(m_progressPercent, 0, Qt::AlignTop);
    box->addLayout(line);
    box->addSpacing(20);

    m_progressBar = new setupui::ThinBar(page);
    m_progressBar->setAccessibleName(i18n("Tiến độ chuẩn bị dịch vụ AI"));
    box->addWidget(m_progressBar);
    box->addSpacing(18);

    m_errorCard = new InfoCard(i18n("Chưa chuẩn bị xong"), QString(), kWarn, page);
    m_errorCard->hide();
    box->addWidget(m_errorCard);
    box->addSpacing(18);

    box->addWidget(new InfoCard(i18n("Máy không có GPU phù hợp?"), i18n("Dùng CPU để nhận dạng và xuất x264. Tốc độ có thể chậm hơn."), kWarn,
                                page));
    box->addStretch(1);
    return page;
}

QWidget *SetupWizard::buildClients()
{
    QVBoxLayout *box = nullptr;
    QWidget *page = makePage(this, &box);
    box->setContentsMargins(kMargin, 14, kMargin, 18);

    box->addWidget(makeLabel(i18n("Chọn ứng dụng bạn muốn kết nối qua MCP. Bạn có thể bỏ qua và cấu hình sau."), uiFont(14, QFont::Normal),
                             kMuted, page));
    box->addSpacing(24);

    m_rowsHost = new QWidget(page);
    auto *rows = new QVBoxLayout(m_rowsHost);
    rows->setContentsMargins(0, 0, 0, 0);
    rows->setSpacing(10);
    box->addWidget(m_rowsHost);

    m_noClients = makeLabel(i18n("Không tìm thấy ứng dụng AI nào trên máy. Bạn có thể bỏ qua và cấu hình sau trong Thiết lập."),
                            uiFont(13, QFont::Medium), kText, page);
    m_noClients->hide();
    box->addWidget(m_noClients);
    box->addSpacing(26);

    auto *card = new QFrame(page);
    card->setProperty("ccRole", QStringLiteral("preview"));
    auto *cardBox = new QVBoxLayout(card);
    cardBox->setContentsMargins(16, 15, 16, 16);
    cardBox->setSpacing(8);
    m_previewPlaceholder = makeLabel(i18n("Bật một ứng dụng để xem cấu hình sẽ được ghi."), uiFont(13, QFont::Medium), kMuted, card);
    m_previewTitle = makeLabel(QString(), uiFont(14, QFont::DemiBold), kText, card);
    m_previewSummary = makeLabel(QString(), uiFont(13, QFont::Normal), kMuted, card);
    m_previewTarget = new setupui::ElidedLabel(monoFont(13), kAccent, card);
    m_previewText = new QPlainTextEdit(card);
    m_previewText->setReadOnly(true);
    m_previewText->setFont(monoFont(12));
    m_previewText->setFrameShape(QFrame::NoFrame);
    m_previewText->setLineWrapMode(QPlainTextEdit::WidgetWidth);
    m_previewText->setWordWrapMode(QTextOption::WrapAtWordBoundaryOrAnywhere);
    m_previewText->setTabChangesFocus(true);
    m_previewText->setTextInteractionFlags(Qt::TextSelectableByMouse | Qt::TextSelectableByKeyboard);
    m_previewText->setAccessibleName(i18n("Bản xem trước cấu hình"));
    m_previewText->viewport()->setAutoFillBackground(false);
    m_previewStatus = makeLabel(QString(), uiFont(13, QFont::Medium), kMuted, card);
    cardBox->addWidget(m_previewPlaceholder);
    cardBox->addWidget(m_previewTitle);
    cardBox->addWidget(m_previewSummary);
    cardBox->addWidget(m_previewTarget);
    cardBox->addWidget(m_previewText);
    cardBox->addWidget(m_previewStatus);
    m_previewCard = card;
    box->addWidget(card);
    box->addSpacing(20);

    m_clientsNote = makeLabel(QString(), uiFont(14, QFont::Normal), kMuted, page);
    box->addWidget(m_clientsNote);
    box->addStretch(1);

    refreshPreview();
    return page;
}

void SetupWizard::showPage(Page page)
{
    m_page = page;
    QWidget *widget = m_pages[int(page)];
    if (m_scroll->widget() != widget) {
        // takeWidget() orphans the old page: keep it owned by the dialog and hidden.
        if (QWidget *old = m_scroll->takeWidget()) {
            old->setParent(this);
            old->hide();
        }
        m_scroll->setWidget(widget);
        widget->show();
    }
    m_scroll->verticalScrollBar()->setValue(0);
    refresh();
    if (m_primary->isEnabled() && !m_primary->isHidden()) {
        m_primary->setFocus(Qt::OtherFocusReason);
    } else {
        m_secondary->setFocus(Qt::OtherFocusReason);
    }
}

void SetupWizard::refresh()
{
    switch (m_page) {
    case Page::Welcome:
        m_headerIcon->setIcon(svg("gamepad-2"));
        m_headerTitle->setText(i18n("Chào mừng đến ContextCut"));
        m_secondary->setLabel(i18n("Thoát"));
        m_secondary->setEnabled(true);
        m_primary->setLabel(i18n("Tiếp tục"));
        m_primary->setIconPath(svg("chevron-right"));
        m_primary->setEnabled(true);
        m_primary->show();
        break;
    case Page::Check:
        m_headerIcon->setIcon(svg("cpu"));
        m_headerTitle->setText(i18n("Kiểm tra máy"));
        m_primary->show();
        if (m_checkState == CheckState::Running) {
            m_secondary->setLabel(i18n("Dừng"));
            m_primary->setLabel(i18n("Đang kiểm tra"));
            m_primary->setIconPath(QString());
            m_primary->setEnabled(false);
        } else if (m_checkState == CheckState::Ready) {
            m_secondary->setLabel(i18n("Quay lại"));
            m_primary->setLabel(i18n("Tiếp tục"));
            m_primary->setIconPath(svg("chevron-right"));
            m_primary->setEnabled(true);
        } else {
            m_secondary->setLabel(i18n("Quay lại"));
            m_primary->setLabel(i18n("Thử lại"));
            m_primary->setIconPath(QString());
            m_primary->setEnabled(bool(m_backend));
        }
        m_secondary->setEnabled(true);
        break;
    case Page::Clients: {
        m_headerIcon->setIcon(svg("cable"));
        m_headerTitle->setText(i18n("Kết nối trợ lý"));
        m_primary->setVisible(!m_changes.isEmpty());
        m_primary->setIconPath(svg("check-white"));
        if (m_op == Op::Apply) {
            m_secondary->setLabel(i18n("Dừng"));
            m_primary->setLabel(i18n("Đang ghi cấu hình"));
            m_primary->setIconPath(QString());
            m_primary->setEnabled(false);
        } else {
            m_secondary->setLabel(anyApplied() ? i18n("Xong") : i18n("Bỏ qua"));
            const Change *pending = find(m_pendingId);
            if (pending) {
                m_primary->setLabel(pending->failed ? i18n("Thử lại") : i18n("Kết nối %1", pending->client));
                if (pending->failed) {
                    m_primary->setIconPath(QString());
                }
                m_primary->setEnabled(bool(m_backend));
            } else {
                m_primary->setLabel(i18n("Kết nối"));
                m_primary->setEnabled(false);
            }
        }
        m_secondary->setEnabled(true);
        break;
    }
    }
    m_headerTitle->setAccessibleName(m_headerTitle->text());
}

SetupWizard::Change *SetupWizard::find(const QString &id)
{
    if (id.isEmpty()) {
        return nullptr;
    }
    for (Change &change : m_changes) {
        if (change.id == id) {
            return &change;
        }
    }
    return nullptr;
}

bool SetupWizard::anyApplied() const
{
    for (const Change &change : m_changes) {
        if (change.applied) {
            return true;
        }
    }
    return false;
}

void SetupWizard::primaryClicked()
{
    switch (m_page) {
    case Page::Welcome:
        showPage(Page::Check);
        if (m_checkState != CheckState::Ready) {
            startCheck();
        }
        break;
    case Page::Check:
        if (m_checkState == CheckState::Ready) {
            showPage(Page::Clients);
        } else if (m_checkState != CheckState::Running) {
            startCheck();
        }
        break;
    case Page::Clients:
        applyPending();
        break;
    }
}

void SetupWizard::secondaryClicked()
{
    switch (m_page) {
    case Page::Welcome:
        reject();
        break;
    case Page::Check:
        if (m_op != Op::None) {
            cancelOperation();
        } else {
            showPage(Page::Welcome);
        }
        break;
    case Page::Clients:
        if (m_op != Op::None) {
            cancelOperation();
        } else {
            // Reached the clients page: skipping or finishing configuration both complete setup.
            accept();
        }
        break;
    }
}

void SetupWizard::showMenu()
{
    QMenu menu(this);
    menu.setObjectName(QStringLiteral("ContextCutSetupMenu"));
    menu.setFont(uiFont(13, QFont::Medium));
    QAction *back = nullptr;
    QAction *stop = nullptr;
    if (m_page != Page::Welcome) {
        back = menu.addAction(i18n("Quay lại bước trước"));
        back->setEnabled(m_op == Op::None);
    }
    if (m_op != Op::None) {
        stop = menu.addAction(i18n("Dừng thao tác đang chạy"));
    }
    QAction *skip = menu.addAction(i18n("Bỏ qua thiết lập lần này"));
    const QSize hint = menu.sizeHint();
    QAction *chosen = menu.exec(m_more->mapToGlobal(QPoint(m_more->width() - hint.width(), m_more->height() + 4)));
    if (!chosen) {
        return;
    }
    if (chosen == back && m_op == Op::None) {
        showPage(m_page == Page::Clients ? Page::Check : Page::Welcome);
    } else if (chosen == stop) {
        cancelOperation();
    } else if (chosen == skip) {
        reject();
    }
}

void SetupWizard::startCheck()
{
    if (m_op != Op::None || !m_backend) {
        return;
    }
    m_op = Op::Start;
    m_checkState = CheckState::Running;
    for (CheckRow *row : {m_python, m_gpu, m_encoder, m_disk}) {
        row->setPending(i18n("Đang kiểm tra"));
    }
    m_progressBar->setValue(0);
    m_progressPercent->setText(QStringLiteral("0%"));
    m_progressMessage->setText(i18n("Đang bắt đầu"));
    m_errorCard->hide();
    refresh();
    m_backend->start(); // may emit synchronously; m_op is already set
}

void SetupWizard::applyPending()
{
    if (m_op != Op::None || !m_backend) {
        return;
    }
    Change *change = find(m_pendingId);
    if (!change || !change->available || change->applied) {
        return;
    }
    m_op = Op::Apply;
    m_applyId = change->id;
    m_lastId = change->id;
    change->failed = false;
    change->cancelled = false;
    change->message.clear();
    refreshRow(*change);
    refreshPreview();
    refresh();
    m_backend->apply(m_applyId);
}

void SetupWizard::cancelOperation()
{
    if (m_op == Op::None) {
        return;
    }
    const Op op = m_op;
    // Clear first: late or synchronous signals from the cancelled run are ignored.
    m_op = Op::None;
    if (op == Op::Start) {
        m_checkState = CheckState::Cancelled;
        m_progressMessage->setText(i18n("Đã dừng. Bấm Thử lại để kiểm tra lại."));
    } else if (Change *change = find(m_applyId)) {
        change->cancelled = true;
        change->message = i18n("Đã dừng. Hãy xem lại cấu hình của ứng dụng này trước khi thử lại.");
        refreshRow(*change);
    }
    m_applyId.clear();
    if (m_backend) {
        m_backend->cancel();
    }
    refreshPreview();
    refresh();
}

void SetupWizard::toggleChange(const QString &id)
{
    if (m_op != Op::None) {
        return;
    }
    Change *change = find(id);
    if (!change || !change->available || change->applied) {
        return;
    }
    const QString previous = m_pendingId;
    m_pendingId = previous == id ? QString() : id;
    m_lastId = m_pendingId;
    if (Change *old = find(previous)) {
        refreshRow(*old);
    }
    refreshRow(*change);
    refreshPreview();
    refresh();
}

void SetupWizard::refreshRow(const Change &change)
{
    ClientRow *row = change.row;
    if (!row) {
        return;
    }
    const bool selected = change.id == m_pendingId;
    row->toggle->setChecked(change.applied || selected);
    row->toggle->setLocked(change.applied);
    row->toggle->setEnabled(change.available);
    row->setCursor(change.available && !change.applied ? Qt::PointingHandCursor : Qt::ArrowCursor);
    setColor(row->name, change.available ? kText : kMuted);

    QString status;
    QRgb color = kMuted;
    if (change.applied) {
        status = i18n("Đã kết nối");
        color = kAccent;
    } else if (m_op == Op::Apply && m_applyId == change.id) {
        status = i18n("Đang ghi");
    } else if (change.failed) {
        status = i18n("Chưa ghi được");
        color = kWarn;
    } else if (change.cancelled) {
        status = i18n("Đã dừng");
        color = kWarn;
    } else if (!change.available) {
        status = i18n("Không khả dụng");
    }
    row->status->setText(status);
    row->status->setVisible(!status.isEmpty());
    setColor(row->status, color);

    const QString state = status.isEmpty() ? (selected ? i18n("Đang xem trước") : i18n("Chưa kết nối")) : status;
    row->toggle->setAccessibleName(i18n("Kết nối %1", change.client));
    row->toggle->setAccessibleDescription(change.target + QStringLiteral(", ") + state);
    row->setAccessibleName(change.client);
    row->setAccessibleDescription(change.summary);
    row->setToolTip(plainTip(change.summary));
}

void SetupWizard::refreshPreview()
{
    const Change *change = find(m_lastId);
    const bool has = change != nullptr;
    m_previewPlaceholder->setVisible(!has);
    m_previewTitle->setVisible(has);
    m_previewSummary->setVisible(has && !change->summary.isEmpty());
    m_previewTarget->setVisible(has && !change->target.isEmpty());
    m_previewText->setVisible(has && !change->preview.isEmpty());
    m_previewPlaceholder->setText(m_changes.isEmpty() ? i18n("Không có cấu hình nào cần ghi.")
                                                      : i18n("Bật một ứng dụng để xem cấu hình sẽ được ghi."));

    if (!has) {
        m_previewStatus->hide();
        m_clientsNote->setText(i18n("Chỉ ghi cấu hình khi bạn xác nhận. Giữ nguyên các máy chủ MCP khác."));
        return;
    }

    m_previewTitle->setText(change->applied ? i18n("Đã thêm vào %1", change->client) : i18n("Cấu hình sẽ thêm vào %1", change->client));
    m_previewSummary->setText(change->summary);
    m_previewTarget->setText(change->target);
    if (m_previewText->toPlainText() != change->preview) {
        m_previewText->setPlainText(change->preview);
        const QFontMetrics metrics(m_previewText->font());
        const int lines = qBound(8, int(change->preview.count(QLatin1Char('\n'))) + 2, 12);
        m_previewText->setFixedHeight(lines * metrics.lineSpacing() + 10);
    }

    QString status;
    QRgb color = kMuted;
    if (m_op == Op::Apply && m_applyId == change->id) {
        status = i18n("Đang ghi cấu hình");
    } else if (change->applied) {
        status = change->message.isEmpty() ? i18n("Đã ghi cấu hình cho %1.", change->client) : change->message;
        color = kAccent;
    } else if (change->failed || change->cancelled) {
        status = change->message.isEmpty() ? i18n("Chưa ghi được cấu hình. Bấm Thử lại.") : change->message;
        color = kWarn;
    }
    m_previewStatus->setText(status);
    m_previewStatus->setVisible(!status.isEmpty());
    setColor(m_previewStatus, color);
    m_clientsNote->setText(i18n("Chỉ ghi cấu hình %1 khi bạn xác nhận. Giữ nguyên các máy chủ MCP khác.", change->client));
}

void SetupWizard::rebuildClientRows(const QJsonObject &report)
{
    for (Change &change : m_changes) {
        if (change.row) {
            change.row->hide();
            change.row->deleteLater();
        }
    }
    m_changes.clear();
    m_pendingId.clear();
    m_lastId.clear();

    auto *rows = static_cast<QVBoxLayout *>(m_rowsHost->layout());
    QSet<QString> seen;
    const QJsonArray clients = report.value(QStringLiteral("clients")).toArray();
    for (const QJsonValue &value : clients) {
        const QJsonObject object = value.toObject();
        Change change;
        change.id = object.value(QStringLiteral("id")).toString();
        if (change.id.isEmpty() || seen.contains(change.id)) {
            continue;
        }
        seen.insert(change.id);
        change.client = object.value(QStringLiteral("client")).toString().trimmed();
        if (change.client.isEmpty()) {
            change.client = change.id;
        }
        change.target = object.value(QStringLiteral("target")).toString();
        change.summary = object.value(QStringLiteral("summary")).toString();
        change.preview = object.value(QStringLiteral("preview")).toString();
        change.available = object.value(QStringLiteral("available")).toBool(false);

        auto *row = new ClientRow(m_rowsHost);
        row->name->setText(change.client);
        row->target->setText(change.target);
        row->target->setVisible(!change.target.isEmpty());
        const QString id = change.id;
        row->onToggle = [this, id]() { toggleChange(id); };
        rows->addWidget(row);
        change.row = row;
        m_changes.append(change);
    }
    for (const Change &change : std::as_const(m_changes)) {
        refreshRow(change);
    }
    m_noClients->setVisible(m_changes.isEmpty());
    refreshPreview();
}

void SetupWizard::onProgress(int percent, const QString &message)
{
    if (m_op == Op::Start) {
        const int value = qBound(0, percent, 100);
        m_progressBar->setValue(value);
        m_progressPercent->setText(QStringLiteral("%1%").arg(value));
        if (!message.trimmed().isEmpty()) {
            m_progressMessage->setText(message.trimmed());
        }
    } else if (m_op == Op::Apply && !message.trimmed().isEmpty()) {
        m_previewStatus->setText(message.trimmed());
        m_previewStatus->show();
        setColor(m_previewStatus, kMuted);
    }
}

void SetupWizard::onReady(const QJsonObject &report)
{
    if (m_op != Op::Start) {
        return;
    }
    m_op = Op::None;
    m_checkState = CheckState::Ready;
    m_python->setResult(report.value(QStringLiteral("python")).toString());
    m_gpu->setResult(report.value(QStringLiteral("gpu")).toString());
    m_encoder->setResult(report.value(QStringLiteral("encoder")).toString());
    m_disk->setResult(report.value(QStringLiteral("disk")).toString());
    m_progressBar->setValue(100);
    m_progressPercent->setText(QStringLiteral("100%"));
    m_progressMessage->setText(i18n("Dịch vụ AI đã sẵn sàng"));
    m_errorCard->hide();
    rebuildClientRows(report);
    refresh();
    if (m_page == Page::Check) {
        m_primary->setFocus(Qt::OtherFocusReason);
    }
}

void SetupWizard::onFailure(const QString &message)
{
    if (m_op == Op::Apply) {
        onApplied(m_applyId, false, message);
        return;
    }
    if (m_op != Op::Start) {
        return;
    }
    m_op = Op::None;
    m_checkState = CheckState::Failed;
    for (CheckRow *row : {m_python, m_gpu, m_encoder, m_disk}) {
        row->setPending(i18n("Chưa có kết quả"));
    }
    m_progressMessage->setText(i18n("Bấm Thử lại để chạy lại."));
    m_errorCard->setBody(message.trimmed().isEmpty() ? i18n("Không rõ nguyên nhân.") : message.trimmed());
    m_errorCard->show();
    refresh();
    if (m_page == Page::Check) {
        m_primary->setFocus(Qt::OtherFocusReason);
    }
}

void SetupWizard::onApplied(const QString &id, bool ok, const QString &message)
{
    if (m_op != Op::Apply || id != m_applyId) {
        return;
    }
    m_op = Op::None;
    m_applyId.clear();
    if (Change *change = find(id)) {
        change->applied = ok;
        change->failed = !ok;
        change->cancelled = false;
        change->message = message.trimmed();
        m_lastId = id;
        if (ok && m_pendingId == id) {
            m_pendingId.clear();
        }
        refreshRow(*change);
    }
    refreshPreview();
    refresh();
}

void SetupWizard::reject()
{
    if (m_op != Op::None) {
        m_op = Op::None;
        m_applyId.clear();
        if (m_backend) {
            m_backend->cancel();
        }
    }
    QDialog::reject();
}

void SetupWizard::keyPressEvent(QKeyEvent *event)
{
    switch (event->key()) {
    case Qt::Key_Escape:
        // Esc stops a running step first; otherwise it skips setup for this run.
        if (m_op != Op::None) {
            cancelOperation();
        } else {
            reject();
        }
        event->accept();
        return;
    case Qt::Key_Return:
    case Qt::Key_Enter:
        // Consent screens: Enter never confirms or closes anything. Buttons respond to Space and clicks.
        event->accept();
        return;
    default:
        break;
    }
    QDialog::keyPressEvent(event);
}

} // namespace ContextCut
