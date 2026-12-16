/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "subtitledialog.h"
#include "modelpicker.h"
#include "setupbackend.h"

#include <KAcceleratorManager>
#include <KLocalizedString>

#include <QAbstractButton>
#include <QComboBox>
#include <QCoreApplication>
#include <QDialog>
#include <QElapsedTimer>
#include <QFileInfo>
#include <QFontDatabase>
#include <QFontMetrics>
#include <QFrame>
#include <QGridLayout>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>
#include <QKeyEvent>
#include <QLabel>
#include <QPainter>
#include <QPointer>
#include <QProcess>
#include <QScreen>
#include <QScrollArea>
#include <QTimer>
#include <QVBoxLayout>

#include <functional>
#include <utility>

namespace ContextCut {

namespace {

// Figma 43:2074 palette (shared with the setup dialog).
constexpr QRgb kPanel = 0xff1b1e23;
constexpr QRgb kField = 0xff131519;
constexpr QRgb kText = 0xffeff2f4;
constexpr QRgb kMuted = 0xffa7b1bb;
constexpr QRgb kAccent = 0xff3ddc97;
constexpr QRgb kWarn = 0xfff5ba55;
constexpr QRgb kError = 0xffff7b72;
constexpr QRgb kTrack = 0xff30363e;
constexpr QRgb kKnobOn = 0xff0b211b;
constexpr QRgb kInset = 0xff193a32;
constexpr QRgb kPrimary = 0xff107254;
constexpr QRgb kPrimaryHover = 0xff148a63;
constexpr QRgb kPrimaryDown = 0xff0d6146;
constexpr QRgb kSecondary = 0xff272e36;
constexpr QRgb kSecondaryHover = 0xff313843;
constexpr QRgb kSecondaryDown = 0xff22272e;
constexpr QRgb kOnInset = 0xff245246;
constexpr QRgb kOnInsetHover = 0xff2c6152;
constexpr QRgb kOnInsetDown = 0xff1f463c;
constexpr QRgb kDisabled = 0xff5d6673;
constexpr QRgb kWhite = 0xffffffff;

constexpr int kWidth = 540;
constexpr int kHeight = 635;
constexpr int kPad = 32;
constexpr int kGap = 22;
constexpr int kFieldHeight = 36;
constexpr int kButtonHeight = 38;

const char kObjectName[] = "ContextCutSubtitles";

QString iconPath(const QString &name)
{
    return QStringLiteral(":/contextcut/model/%1.svg").arg(name);
}

/** Icons are black-stroke SVGs: render at device resolution, then recolour every opaque pixel. */
QPixmap tinted(const QString &name, int size, QColor color, qreal dpr)
{
    const QIcon icon(iconPath(name));
    QImage image = icon.pixmap(QSize(size, size), dpr).toImage().convertToFormat(QImage::Format_ARGB32_Premultiplied);
    if (image.isNull()) {
        return {};
    }
    QPainter painter(&image);
    painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
    painter.fillRect(image.rect(), color);
    painter.end();
    QPixmap out = QPixmap::fromImage(image);
    out.setDevicePixelRatio(image.width() / qreal(size));
    return out;
}

void loadFonts()
{
    static bool done = false;
    if (done) {
        return;
    }
    done = true;
    if (!QFontDatabase::hasFamily(QStringLiteral("Be Vietnam Pro"))) {
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/BeVietnamPro-Medium.ttf"));
        QFontDatabase::addApplicationFont(QStringLiteral(":/contextcut/fonts/BeVietnamPro-SemiBold.ttf"));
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

void setColor(QWidget *widget, QRgb color)
{
    QPalette palette = widget->palette();
    palette.setColor(QPalette::WindowText, QColor(color));
    palette.setColor(QPalette::Text, QColor(color));
    widget->setPalette(palette);
}

QLabel *makeLabel(const QString &text, const QFont &font, QRgb color, QWidget *parent, bool wrap = false)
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
    return QStringLiteral(R"(
QDialog#ContextCutSubtitles { background-color: #1b1e23; }
#ContextCutSubtitles QScrollArea#ccSubScroll,
#ContextCutSubtitles QScrollArea#ccSubScroll > QWidget > QWidget { background: transparent; border: none; }
#ContextCutSubtitles QFrame[ccRole="inset"] { background-color: #193a32; border: none; border-radius: 12px; }
#ContextCutSubtitles QLabel[ccRole="badge"] { background-color: #193a32; color: #3ddc97; border: none; border-radius: 10px; padding: 2px 10px; }
#ContextCutSubtitles QComboBox {
    background-color: #131519; color: #eff2f4; border: 1px solid #131519; border-radius: 7px;
    padding: 0px 34px 0px 12px; min-height: 34px; max-height: 34px;
}
#ContextCutSubtitles QComboBox:hover { background-color: #171a1e; border-color: #171a1e; }
#ContextCutSubtitles QComboBox:focus { border-color: #3ddc97; }
#ContextCutSubtitles QComboBox:disabled { color: #5d6673; }
#ContextCutSubtitles QComboBox::drop-down { border: none; width: 30px; }
#ContextCutSubtitles QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
#ContextCutSubtitles QComboBox QAbstractItemView {
    background-color: #131519; color: #eff2f4; border: 1px solid #30363e; outline: 0px; padding: 4px;
    selection-background-color: #24292f; selection-color: #eff2f4;
}
#ContextCutSubtitles QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0px; }
#ContextCutSubtitles QScrollBar::handle:vertical { background-color: #30363e; border-radius: 4px; min-height: 32px; }
#ContextCutSubtitles QScrollBar::add-line:vertical, #ContextCutSubtitles QScrollBar::sub-line:vertical { height: 0px; border: none; }
#ContextCutSubtitles QScrollBar::add-page:vertical, #ContextCutSubtitles QScrollBar::sub-page:vertical { background: transparent; }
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

/** Tinted SVG icon. */
class IconWidget final : public QWidget
{
public:
    IconWidget(const QString &name, int size, QRgb color, QWidget *parent)
        : QWidget(parent)
        , m_name(name)
        , m_size(size)
        , m_color(color)
    {
        setFixedSize(size, size);
        setAttribute(Qt::WA_TransparentForMouseEvents);
    }
    void setIcon(const QString &name, QRgb color)
    {
        m_name = name;
        m_color = color;
        update();
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.drawPixmap(0, 0, tinted(m_name, m_size, QColor(m_color), devicePixelRatioF()));
    }

private:
    QString m_name;
    int m_size;
    QRgb m_color;
};

/** Combo box with a tinted chevron (the SVG asset is black). */
class Combo final : public QComboBox
{
public:
    explicit Combo(QWidget *parent)
        : QComboBox(parent)
    {
        setFont(uiFont(14, QFont::Medium));
        setFixedHeight(kFieldHeight);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        setMinimumWidth(160);
        setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
        setMinimumContentsLength(12);
    }

protected:
    void paintEvent(QPaintEvent *event) override
    {
        QComboBox::paintEvent(event);
        QPainter painter(this);
        const int size = 16;
        painter.drawPixmap(width() - 12 - size, (height() - size) / 2,
                           tinted(QStringLiteral("chevron-down"), size, QColor(isEnabled() ? kMuted : kDisabled), devicePixelRatioF()));
    }
};

/** Hand painted pill button; text is elided, never clipped. */
class Pill final : public QAbstractButton
{
public:
    enum class Role { Primary, Secondary, OnInset };

    Pill(Role role, const QString &text, QWidget *parent)
        : QAbstractButton(parent)
        , m_role(role)
    {
        KAcceleratorManager::setNoAccel(this);
        setText(text);
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
        setFont(uiFont(role == Role::OnInset ? 13 : 14, QFont::DemiBold));
        setFixedHeight(role == Role::OnInset ? 32 : kButtonHeight);
        setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Fixed);
    }
    void setIconName(const QString &name)
    {
        m_icon = name;
        updateGeometry();
        update();
    }
    QSize sizeHint() const override
    {
        const QFontMetrics fm(font());
        int w = fm.horizontalAdvance(text()) + (m_role == Role::OnInset ? 28 : 40);
        if (!m_icon.isEmpty()) {
            w += 16 + 8;
        }
        return {w, height()};
    }
    QSize minimumSizeHint() const override
    {
        return {72, height()};
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const bool down = isDown();
        const bool hover = underMouse();
        QRgb bg;
        QRgb fg = kText;
        switch (m_role) {
        case Role::Primary:
            bg = down ? kPrimaryDown : (hover ? kPrimaryHover : kPrimary);
            fg = kWhite;
            break;
        case Role::Secondary:
            bg = down ? kSecondaryDown : (hover ? kSecondaryHover : kSecondary);
            break;
        case Role::OnInset:
        default:
            bg = down ? kOnInsetDown : (hover ? kOnInsetHover : kOnInset);
            fg = kAccent;
            break;
        }
        if (!isEnabled()) {
            bg = kSecondaryDown;
            fg = kDisabled;
        }
        const QRectF r = QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5);
        const qreal radius = r.height() / 2;
        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(bg));
        painter.drawRoundedRect(r, radius, radius);
        if (hasFocus()) {
            drawFocusRing(painter, rect(), radius + 0.5);
        }
        const int pad = m_role == Role::OnInset ? 14 : 20;
        const QFontMetrics fm(font());
        const int iconW = m_icon.isEmpty() ? 0 : 16 + 8;
        const int avail = qMax(0, width() - 2 * pad - iconW);
        const QString shown = fm.elidedText(text(), Qt::ElideRight, avail);
        const int contentW = iconW + fm.horizontalAdvance(shown);
        int x = (width() - contentW) / 2;
        if (!m_icon.isEmpty()) {
            painter.drawPixmap(x, (height() - 16) / 2, tinted(m_icon, 16, QColor(fg), devicePixelRatioF()));
            x += iconW;
        }
        painter.setPen(QColor(fg));
        painter.setFont(font());
        painter.drawText(QRect(x, 0, width() - x, height()), Qt::AlignVCenter | Qt::AlignLeft, shown);
    }

private:
    Role m_role;
    QString m_icon;
};

/** Whole-row switch: label on the left, track on the right; Space toggles. */
class SwitchRow final : public QAbstractButton
{
public:
    SwitchRow(const QString &text, bool on, QWidget *parent)
        : QAbstractButton(parent)
    {
        KAcceleratorManager::setNoAccel(this);
        setText(text);
        setAccessibleName(text);
        setCheckable(true);
        setChecked(on);
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_Hover);
        setCursor(Qt::PointingHandCursor);
        setFont(uiFont(14, QFont::Medium));
        setFixedHeight(28);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
    }
    QSize sizeHint() const override
    {
        return {QFontMetrics(font()).horizontalAdvance(text()) + 60, 28};
    }
    QSize minimumSizeHint() const override
    {
        return {120, 28};
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        const QRectF track(width() - 40, (height() - 22) / 2.0, 40, 22);
        const QFontMetrics fm(font());
        painter.setFont(font());
        painter.setPen(QColor(isEnabled() ? kText : kDisabled));
        painter.drawText(QRect(0, 0, int(track.left()) - 12, height()), Qt::AlignVCenter | Qt::AlignLeft,
                         fm.elidedText(text(), Qt::ElideRight, int(track.left()) - 12));
        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(isChecked() ? (isEnabled() ? kAccent : kDisabled) : kTrack));
        painter.drawRoundedRect(track, 11, 11);
        const qreal knob = 16;
        const qreal kx = isChecked() ? track.right() - 3 - knob : track.left() + 3;
        painter.setBrush(QColor(isChecked() ? kKnobOn : kMuted));
        painter.drawEllipse(QRectF(kx, track.top() + 3, knob, knob));
        if (hasFocus()) {
            drawFocusRing(painter, track.adjusted(-2, -2, 2, 2), 13);
        }
    }
};

/** 4 px progress bar; value -1 animates an indeterminate segment. */
class ThinBar final : public QWidget
{
public:
    explicit ThinBar(QWidget *parent)
        : QWidget(parent)
    {
        setFixedHeight(4);
        m_timer.setInterval(33);
        QObject::connect(&m_timer, &QTimer::timeout, this, [this]() {
            m_phase = (m_phase + 2) % 200;
            update();
        });
    }
    void setValue(int value)
    {
        m_value = value;
        if (value < 0 && isVisible()) {
            m_timer.start();
        } else {
            m_timer.stop();
        }
        update();
    }

protected:
    void showEvent(QShowEvent *) override
    {
        if (m_value < 0) {
            m_timer.start();
        }
    }
    void hideEvent(QHideEvent *) override
    {
        m_timer.stop();
    }
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(kTrack));
        painter.drawRoundedRect(rect(), 2, 2);
        painter.setBrush(QColor(kAccent));
        if (m_value >= 0) {
            painter.drawRoundedRect(QRectF(0, 0, width() * qBound(0, m_value, 100) / 100.0, height()), 2, 2);
        } else {
            const qreal seg = width() * 0.3;
            const qreal x = (width() + seg) * m_phase / 200.0 - seg;
            painter.setClipRect(rect());
            painter.drawRoundedRect(QRectF(x, 0, seg, height()), 2, 2);
        }
    }

private:
    QTimer m_timer;
    int m_value = -1;
    int m_phase = 0;
};

class SubtitleDialog final : public QDialog
{
public:
    explicit SubtitleDialog(QWidget *mainWindow);
    ~SubtitleDialog() override;

    void refreshStatus();

protected:
    void keyPressEvent(QKeyEvent *event) override;
    void changeEvent(QEvent *event) override;
    void showEvent(QShowEvent *event) override;

private:
    enum class Tone { Info, Warn, Error, Ok, Busy };

    QString python() const;
    void setMessage(Tone tone, const QString &text, const QString &action = {});
    void applyStatus(const QJsonObject &status);
    void fillTracks();
    void setModel(const QString &id, const QString &name);
    void pickModel();
    void submit();
    void cancelRun();
    void onRunLine(const QJsonObject &obj);
    void onRunFinished(int code, QProcess::ExitStatus status);
    void updateState();
    void showReadiness();
    void messageAction();

    QPointer<QWidget> m_main;

    // Status snapshot.
    bool m_statusOk = false;
    bool m_saved = false;
    bool m_zoneAvailable = false;
    qint64 m_revision = 0;
    QString m_session;
    QString m_sequence;
    QJsonArray m_sources;
    QString m_modelId;
    QString m_modelName;
    bool m_modelChosenHere = false;

    // Processes.
    QProcess *m_status = nullptr;
    QByteArray m_statusOut;
    QTimer m_statusTimeout;
    QElapsedTimer m_lastRefresh;
    QProcess *m_run = nullptr;
    QByteArray m_runBuffer;
    QByteArray m_runErr;
    bool m_runFinal = false;
    bool m_cancelling = false;
    bool m_lastWasRunError = false;
    bool m_keepMessage = false; // final run message stays through the follow-up status refresh

    // Widgets.
    QLabel *m_badge = nullptr;
    Combo *m_source = nullptr;
    Combo *m_track = nullptr;
    Combo *m_language = nullptr;
    Combo *m_zone = nullptr;
    Combo *m_device = nullptr;
    QLabel *m_modelLabel = nullptr;
    Pill *m_modelButton = nullptr;
    SwitchRow *m_pause = nullptr;
    SwitchRow *m_replace = nullptr;
    QWidget *m_messageRow = nullptr;
    IconWidget *m_messageIcon = nullptr;
    QLabel *m_message = nullptr;
    Pill *m_messageButton = nullptr;
    ThinBar *m_bar = nullptr;
    Pill *m_close = nullptr;
    Pill *m_submit = nullptr;
};

SubtitleDialog::SubtitleDialog(QWidget *mainWindow)
    : QDialog(mainWindow, Qt::Window | Qt::WindowTitleHint | Qt::WindowSystemMenuHint | Qt::WindowCloseButtonHint)
    , m_main(mainWindow)
{
    loadFonts();
    setObjectName(QLatin1String(kObjectName));
    setModal(false);
    setWindowModality(Qt::NonModal);
    setWindowTitle(i18n("Tạo phụ đề"));
    setWindowIcon(QIcon(iconPath(QStringLiteral("captions"))));
    setStyleSheet(styleSheetText());
    setFont(uiFont(14, QFont::Medium));
    setColor(this, kText);

    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(0, 0, 0, 0);
    root->setSpacing(0);

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("ccSubScroll"));
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    auto *body = new QWidget(scroll);
    auto *box = new QVBoxLayout(body);
    box->setContentsMargins(kPad, kPad, kPad, 8);
    box->setSpacing(kGap);
    scroll->setWidget(body);
    root->addWidget(scroll, 1);

    // Header.
    auto *header = new QHBoxLayout;
    header->setSpacing(10);
    header->addWidget(new IconWidget(QStringLiteral("captions"), 24, kAccent, body));
    header->addWidget(makeLabel(i18n("Tạo phụ đề"), uiFont(19, QFont::DemiBold), kText, body));
    header->addStretch(1);
    m_badge = makeLabel(QString(), uiFont(12, QFont::DemiBold), kAccent, body);
    m_badge->setProperty("ccRole", QStringLiteral("badge"));
    m_badge->setMaximumWidth(200);
    m_badge->hide();
    header->addWidget(m_badge);
    box->addLayout(header);

    // Form.
    auto *grid = new QGridLayout;
    grid->setHorizontalSpacing(16);
    grid->setVerticalSpacing(12);
    grid->setColumnStretch(1, 1);
    int row = 0;
    auto addRow = [&](const QString &label, Combo *combo) {
        auto *l = makeLabel(label, uiFont(14, QFont::Medium), kText, body);
        l->setBuddy(combo);
        combo->setAccessibleName(label);
        grid->addWidget(l, row, 0, Qt::AlignVCenter | Qt::AlignLeft);
        grid->addWidget(combo, row, 1);
        ++row;
    };
    m_source = new Combo(body);
    m_track = new Combo(body);
    m_language = new Combo(body);
    m_language->addItem(i18n("Tiếng Việt"), QStringLiteral("vi"));
    m_language->addItem(i18n("Tiếng Anh"), QStringLiteral("en"));
    m_language->addItem(i18n("Tự động"), QStringLiteral("auto"));
    m_zone = new Combo(body);
    m_zone->addItem(i18n("Toàn timeline"), false);
    m_zone->addItem(i18n("Vùng đã chọn"), true);
    m_device = new Combo(body);
    m_device->addItem(i18n("Tự động"), QStringLiteral("auto"));
    m_device->addItem(i18n("CPU"), QStringLiteral("cpu"));
    m_device->addItem(i18n("GPU CUDA"), QStringLiteral("cuda"));
    addRow(i18n("Nguồn"), m_source);
    addRow(i18n("Kênh âm thanh"), m_track);
    addRow(i18n("Ngôn ngữ"), m_language);
    addRow(i18n("Phạm vi"), m_zone);
    addRow(i18n("Thiết bị"), m_device);
    box->addLayout(grid);

    // Model inset.
    auto *inset = new QFrame(body);
    inset->setProperty("ccRole", QStringLiteral("inset"));
    auto *insetBox = new QHBoxLayout(inset);
    insetBox->setContentsMargins(16, 14, 14, 14);
    insetBox->setSpacing(12);
    auto *insetText = new QVBoxLayout;
    insetText->setSpacing(4);
    insetText->addWidget(makeLabel(i18n("Mô hình nhận dạng"), uiFont(12, QFont::Medium), kMuted, inset));
    m_modelLabel = makeLabel(i18n("Chưa chọn mô hình"), uiFont(15, QFont::DemiBold), kText, inset, true);
    m_modelLabel->setMinimumWidth(80);
    insetText->addWidget(m_modelLabel);
    insetBox->addLayout(insetText, 1);
    m_modelButton = new Pill(Pill::Role::OnInset, i18n("Chọn mô hình"), inset);
    m_modelButton->setIconName(QStringLiteral("sliders-horizontal"));
    insetBox->addWidget(m_modelButton, 0, Qt::AlignVCenter);
    box->addWidget(inset);

    // Switches.
    auto *switches = new QVBoxLayout;
    switches->setSpacing(12);
    m_pause = new SwitchRow(i18n("Tách câu theo khoảng nghỉ"), true, body);
    m_replace = new SwitchRow(i18n("Ghi đè phụ đề hiện có"), false, body);
    switches->addWidget(m_pause);
    switches->addWidget(m_replace);
    box->addLayout(switches);

    // Message + progress.
    m_messageRow = new QWidget(body);
    auto *msg = new QVBoxLayout(m_messageRow);
    msg->setContentsMargins(0, 0, 0, 0);
    msg->setSpacing(10);
    auto *msgLine = new QHBoxLayout;
    msgLine->setSpacing(10);
    m_messageIcon = new IconWidget(QStringLiteral("info"), 16, kMuted, m_messageRow);
    msgLine->addWidget(m_messageIcon, 0, Qt::AlignTop);
    m_message = makeLabel(QString(), uiFont(13, QFont::Medium), kMuted, m_messageRow, true);
    m_message->setTextInteractionFlags(Qt::TextSelectableByMouse);
    msgLine->addWidget(m_message, 1);
    m_messageButton = new Pill(Pill::Role::Secondary, QString(), m_messageRow);
    m_messageButton->setIconName(QStringLiteral("refresh-cw"));
    m_messageButton->hide();
    msgLine->addWidget(m_messageButton, 0, Qt::AlignVCenter);
    msg->addLayout(msgLine);
    m_bar = new ThinBar(m_messageRow);
    m_bar->hide();
    msg->addWidget(m_bar);
    m_messageRow->hide();
    box->addWidget(m_messageRow);
    box->addStretch(1);

    // Footer (outside the scroll area so actions stay reachable on small screens).
    auto *footer = new QHBoxLayout;
    footer->setContentsMargins(kPad, 14, kPad, 24);
    footer->setSpacing(10);
    footer->addStretch(1);
    m_close = new Pill(Pill::Role::Secondary, i18n("Đóng"), this);
    m_submit = new Pill(Pill::Role::Primary, i18n("Tạo phụ đề"), this);
    m_submit->setIconName(QStringLiteral("captions"));
    footer->addWidget(m_close);
    footer->addWidget(m_submit);
    root->addLayout(footer);

    setTabOrder(m_source, m_track);
    setTabOrder(m_track, m_language);
    setTabOrder(m_language, m_zone);
    setTabOrder(m_zone, m_device);
    setTabOrder(m_device, m_modelButton);
    setTabOrder(m_modelButton, m_pause);
    setTabOrder(m_pause, m_replace);
    setTabOrder(m_replace, m_messageButton);
    setTabOrder(m_messageButton, m_close);
    setTabOrder(m_close, m_submit);

    connect(m_source, &QComboBox::currentIndexChanged, this, [this]() {
        fillTracks();
        updateState();
    });
    connect(m_modelButton, &QAbstractButton::clicked, this, [this]() { pickModel(); });
    connect(m_close, &QAbstractButton::clicked, this, [this]() { hide(); });
    connect(m_submit, &QAbstractButton::clicked, this, [this]() {
        if (m_run) {
            cancelRun();
        } else {
            submit();
        }
    });
    connect(m_messageButton, &QAbstractButton::clicked, this, [this]() { messageAction(); });

    m_statusTimeout.setSingleShot(true);
    connect(&m_statusTimeout, &QTimer::timeout, this, [this]() {
        if (m_status) {
            // Status only reads state; stopping it is safe.
            m_status->kill();
        }
    });

    // Size: design size, clamped to the screen (1280x800 at 150 % leaves ~533 logical px).
    setMinimumSize(380, 360);
    QScreen *screen = mainWindow ? mainWindow->screen() : QGuiApplication::primaryScreen();
    QSize size(kWidth, kHeight);
    if (screen) {
        const QRect avail = screen->availableGeometry();
        size = size.boundedTo(avail.size() - QSize(40, 60));
        const QRect anchor = mainWindow && mainWindow->isVisible() ? mainWindow->frameGeometry() : avail;
        QRect geo(QPoint(0, 0), size);
        geo.moveCenter(anchor.center());
        geo.moveTop(qMax(avail.top() + 30, geo.top()));
        geo.moveLeft(qBound(avail.left(), geo.left(), avail.right() - size.width()));
        resize(size);
        move(geo.topLeft());
    } else {
        resize(size);
    }
    updateState();
}

SubtitleDialog::~SubtitleDialog()
{
    if (m_status) {
        m_status->disconnect(this);
        m_status->kill();
        m_status->waitForFinished(2000);
    }
    if (m_run) {
        // App is closing: ask for a clean stop first, then let QProcess tear it down.
        m_run->disconnect(this);
        m_run->write("cancel\n");
        m_run->closeWriteChannel();
        if (!m_run->waitForFinished(5000)) {
            m_run->kill();
            m_run->waitForFinished(2000);
        }
    }
}

QString SubtitleDialog::python() const
{
    return SetupBackend::projectDir() + QStringLiteral("/.venv/Scripts/python.exe");
}

void SubtitleDialog::setMessage(Tone tone, const QString &text, const QString &action)
{
    if (text.isEmpty()) {
        m_messageRow->hide();
        return;
    }
    QString icon = QStringLiteral("info");
    QRgb color = kMuted;
    switch (tone) {
    case Tone::Warn:
        icon = QStringLiteral("triangle-alert");
        color = kWarn;
        break;
    case Tone::Error:
        icon = QStringLiteral("circle-x");
        color = kError;
        break;
    case Tone::Ok:
        icon = QStringLiteral("circle-check");
        color = kAccent;
        break;
    case Tone::Busy:
        icon = QStringLiteral("loader");
        color = kAccent;
        break;
    case Tone::Info:
    default:
        break;
    }
    m_messageIcon->setIcon(icon, color);
    m_message->setText(text);
    setColor(m_message, tone == Tone::Info || tone == Tone::Busy ? kMuted : color);
    m_messageButton->setText(action);
    m_messageButton->setVisible(!action.isEmpty());
    m_messageButton->updateGeometry();
    m_bar->setVisible(tone == Tone::Busy);
    m_messageRow->show();
}

void SubtitleDialog::refreshStatus()
{
    if (m_status || m_run) {
        return;
    }
    m_lastRefresh.start();
    const QString exe = python();
    if (!QFileInfo::exists(exe)) {
        m_statusOk = false;
        setMessage(Tone::Warn, i18n("Chưa cài dịch vụ AI. Chạy lại thiết lập ContextCut rồi mở lại cửa sổ này."), i18n("Thử lại"));
        updateState();
        return;
    }
    m_statusOut.clear();
    m_status = new QProcess(this);
    m_status->setWorkingDirectory(SetupBackend::projectDir());
    m_status->setProcessChannelMode(QProcess::SeparateChannels);
    connect(m_status, &QProcess::readyReadStandardOutput, this, [this]() { m_statusOut += m_status->readAllStandardOutput(); });
    connect(m_status, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error != QProcess::FailedToStart || !m_status) {
            return;
        }
        m_status->deleteLater();
        m_status = nullptr;
        m_statusTimeout.stop();
        m_statusOk = false;
        setMessage(Tone::Error, i18n("Không chạy được dịch vụ AI."), i18n("Thử lại"));
        updateState();
    });
    connect(m_status, &QProcess::finished, this, [this](int code, QProcess::ExitStatus exitStatus) {
        m_statusTimeout.stop();
        QProcess *proc = m_status;
        m_status = nullptr;
        m_statusOut += proc->readAllStandardOutput();
        const QByteArray err = proc->readAllStandardError().right(600);
        proc->deleteLater();
        QJsonObject status;
        QString errorMessage;
        for (const QByteArray &line : m_statusOut.split('\n')) {
            const QJsonDocument doc = QJsonDocument::fromJson(line.trimmed());
            if (!doc.isObject()) {
                continue;
            }
            const QJsonObject obj = doc.object();
            const QString type = obj.value(QStringLiteral("type")).toString();
            if (type == QStringLiteral("status")) {
                status = obj;
            } else if (type == QStringLiteral("error")) {
                errorMessage = obj.value(QStringLiteral("message")).toString();
            }
        }
        if (!status.isEmpty()) {
            applyStatus(status);
            return;
        }
        m_statusOk = false;
        if (errorMessage.isEmpty()) {
            errorMessage = exitStatus == QProcess::CrashExit ? i18n("Không đọc được trạng thái dự án (quá thời gian hoặc bị dừng).")
                                                             : i18n("Không đọc được trạng thái dự án (mã %1).", code);
            const QString detail = QString::fromUtf8(err).trimmed();
            if (!detail.isEmpty()) {
                errorMessage += QStringLiteral("\n") + detail.section(QLatin1Char('\n'), -1);
            }
        }
        setMessage(Tone::Error, errorMessage, i18n("Thử lại"));
        updateState();
    });
    const QStringList args{QStringLiteral("-X"), QStringLiteral("utf8"), QStringLiteral("-m"), QStringLiteral("contextcut_ai.subtitle_session"),
                           QStringLiteral("status"), QStringLiteral("--pid"), QString::number(QCoreApplication::applicationPid())};
    m_statusTimeout.start(20000);
    m_status->start(exe, args, QIODevice::ReadOnly);
    if (!m_keepMessage) {
        setMessage(Tone::Busy, i18n("Đang đọc dự án đang mở..."));
        m_bar->setValue(-1);
    }
    updateState();
}

void SubtitleDialog::applyStatus(const QJsonObject &status)
{
    m_statusOk = true;
    m_revision = status.value(QStringLiteral("revision")).toInteger();
    m_session = status.value(QStringLiteral("session")).toString();
    m_sequence = status.value(QStringLiteral("sequence")).toString();
    m_saved = status.value(QStringLiteral("saved")).toBool();
    m_zoneAvailable = status.value(QStringLiteral("zone")).toBool();
    m_sources = status.value(QStringLiteral("sources")).toArray();
    if (!m_modelChosenHere || status.value(QStringLiteral("model")).toString() == m_modelId) {
        const QString id = status.value(QStringLiteral("model")).toString();
        QString name = status.value(QStringLiteral("model_name")).toString();
        if (!id.isEmpty() || !m_modelChosenHere) {
            setModel(id, name.isEmpty() ? id : name);
        }
    }

    // Sources: keep the current pick when it still exists.
    const QString previous = m_source->currentData().toString();
    {
        const QSignalBlocker block(m_source);
        m_source->clear();
        for (const QJsonValue &value : std::as_const(m_sources)) {
            const QJsonObject src = value.toObject();
            const QString id = src.value(QStringLiteral("id")).toVariant().toString();
            QString name = src.value(QStringLiteral("name")).toString();
            if (name.isEmpty()) {
                name = id;
            }
            m_source->addItem(name, id);
        }
        const int keep = m_source->findData(previous);
        m_source->setCurrentIndex(keep >= 0 ? keep : (m_source->count() > 0 ? 0 : -1));
    }
    fillTracks();

    // Zone: only offer "selected zone" when one exists (combo is disabled otherwise).
    if (!m_zoneAvailable && m_zone->currentIndex() == 1) {
        m_zone->setCurrentIndex(0);
    }
    showReadiness();
    updateState();
}

void SubtitleDialog::showReadiness()
{
    if (!m_keepMessage && !m_run && m_statusOk) {
        if (m_sources.isEmpty()) {
            setMessage(Tone::Warn, i18n("Timeline chưa có bản ghi nào có tiếng. Bạn vẫn có thể chọn mô hình trước."));
        } else if (!m_saved) {
            setMessage(Tone::Warn, i18n("Dự án chưa được lưu. Nhấn Ctrl+S trong cửa sổ chính rồi quay lại."), i18n("Kiểm tra lại"));
        } else if (m_modelId.isEmpty()) {
            setMessage(Tone::Info, i18n("Chọn mô hình nhận dạng để bắt đầu."));
        } else {
            setMessage(Tone::Info, QString());
        }
    }
}

void SubtitleDialog::fillTracks()
{
    const QString source = m_source->currentData().toString();
    const int previous = m_track->currentData().isValid() ? m_track->currentData().toInt() : -1;
    const QSignalBlocker block(m_track);
    m_track->clear();
    m_track->addItem(i18n("Theo sơ đồ"), -1);
    for (const QJsonValue &value : std::as_const(m_sources)) {
        const QJsonObject src = value.toObject();
        if (src.value(QStringLiteral("id")).toVariant().toString() != source) {
            continue;
        }
        for (const QJsonValue &t : src.value(QStringLiteral("tracks")).toArray()) {
            const QJsonObject track = t.toObject();
            const int index = track.value(QStringLiteral("index")).toInt(-1);
            const QString name = track.value(QStringLiteral("name")).toString();
            m_track->addItem(name.isEmpty() ? i18n("Kênh %1", index) : i18n("Kênh %1: %2", index, name), index);
        }
    }
    const int keep = m_track->findData(previous);
    m_track->setCurrentIndex(keep >= 0 ? keep : 0);
}

void SubtitleDialog::setModel(const QString &id, const QString &name)
{
    m_modelId = id;
    m_modelName = name.isEmpty() ? id : name;
    if (id.isEmpty()) {
        m_modelLabel->setText(i18n("Chưa chọn mô hình"));
        setColor(m_modelLabel, kMuted);
        m_modelButton->setText(i18n("Chọn mô hình"));
        m_badge->hide();
    } else {
        m_modelLabel->setText(m_modelName);
        setColor(m_modelLabel, kText);
        m_modelButton->setText(i18n("Đổi mô hình"));
        m_badge->setText(m_modelChosenHere ? i18n("Đã đặt mặc định") : i18n("Có trên máy"));
        m_badge->setToolTip(m_modelName);
        m_badge->show();
    }
    m_modelButton->updateGeometry();
    updateState();
}

void SubtitleDialog::pickModel()
{
    QWidget *parent = m_main ? m_main.data() : parentWidget();
    QPointer<SubtitleDialog> guard(this);
    showModelPicker(parent, [guard](const QString &id, const QString &name) {
        if (!guard || id.isEmpty()) {
            return;
        }
        guard->m_modelChosenHere = true;
        guard->setModel(id, name);
        guard->showReadiness();
        guard->refreshStatus();
    });
}

void SubtitleDialog::submit()
{
    if (m_run || !m_statusOk || !m_saved || m_modelId.isEmpty() || m_source->currentIndex() < 0) {
        return;
    }
    QJsonObject request;
    request.insert(QStringLiteral("session"), m_session);
    request.insert(QStringLiteral("sequence"), m_sequence);
    request.insert(QStringLiteral("revision"), m_revision);
    request.insert(QStringLiteral("recording"), m_source->currentData().toString());
    request.insert(QStringLiteral("track"), m_track->currentData().isValid() ? m_track->currentData().toInt() : -1);
    request.insert(QStringLiteral("language"), m_language->currentData().toString());
    request.insert(QStringLiteral("zone"), m_zoneAvailable && m_zone->currentData().toBool());
    request.insert(QStringLiteral("device"), m_device->currentData().toString());
    request.insert(QStringLiteral("model"), m_modelId);
    request.insert(QStringLiteral("replace"), m_replace->isChecked());
    request.insert(QStringLiteral("pause"), m_pause->isChecked());
    const QString json = QString::fromUtf8(QJsonDocument(request).toJson(QJsonDocument::Compact));

    m_lastWasRunError = false;
    m_keepMessage = false;
    m_runFinal = false;
    m_cancelling = false;
    m_runBuffer.clear();
    m_runErr.clear();
    m_run = new QProcess(this);
    m_run->setWorkingDirectory(SetupBackend::projectDir());
    m_run->setProcessChannelMode(QProcess::SeparateChannels);
    connect(m_run, &QProcess::readyReadStandardOutput, this, [this]() {
        if (!m_run) {
            return;
        }
        m_runBuffer += m_run->readAllStandardOutput();
        int nl;
        while ((nl = m_runBuffer.indexOf('\n')) >= 0) {
            const QByteArray line = m_runBuffer.left(nl).trimmed();
            m_runBuffer.remove(0, nl + 1);
            const QJsonDocument doc = QJsonDocument::fromJson(line);
            if (doc.isObject()) {
                onRunLine(doc.object());
            }
        }
    });
    connect(m_run, &QProcess::readyReadStandardError, this, [this]() {
        if (m_run) {
            m_runErr = QByteArray(m_runErr + m_run->readAllStandardError()).right(2000);
        }
    });
    connect(m_run, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error != QProcess::FailedToStart || !m_run) {
            return;
        }
        m_run->deleteLater();
        m_run = nullptr;
        m_lastWasRunError = true;
        setMessage(Tone::Error, i18n("Không chạy được dịch vụ AI."), i18n("Thử lại"));
        updateState();
    });
    connect(m_run, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) { onRunFinished(code, status); });
    const QStringList args{QStringLiteral("-X"),     QStringLiteral("utf8"), QStringLiteral("-m"),
                           QStringLiteral("contextcut_ai.subtitle_session"), QStringLiteral("run"), QStringLiteral("--pid"),
                           QString::number(QCoreApplication::applicationPid()), QStringLiteral("--request"), json};
    setMessage(Tone::Busy, i18n("Đang chuẩn bị..."));
    m_bar->setValue(-1);
    m_run->start(python(), args, QIODevice::ReadWrite);
    updateState();
}

void SubtitleDialog::onRunLine(const QJsonObject &obj)
{
    const QString type = obj.value(QStringLiteral("type")).toString();
    const QString message = obj.value(QStringLiteral("message")).toString();
    if (type == QStringLiteral("progress")) {
        if (m_cancelling) {
            return;
        }
        const int percent = obj.value(QStringLiteral("percent")).toInt(-1);
        QString text = message.isEmpty() ? i18n("Đang tạo phụ đề...") : message;
        if (percent >= 0) {
            text = i18n("%1 (%2%)", text, qBound(0, percent, 100));
        }
        setMessage(Tone::Busy, text);
        m_bar->setValue(percent >= 0 ? qBound(0, percent, 100) : -1);
    } else if (type == QStringLiteral("done")) {
        m_runFinal = true;
        m_lastWasRunError = false;
        setMessage(Tone::Ok, message.isEmpty() ? i18n("Đã tạo phụ đề. Có thể hoàn tác bằng Ctrl+Z.") : message);
    } else if (type == QStringLiteral("error")) {
        m_runFinal = true;
        m_lastWasRunError = true;
        setMessage(Tone::Error, message.isEmpty() ? i18n("Tạo phụ đề thất bại.") : message, i18n("Thử lại"));
    }
}

void SubtitleDialog::onRunFinished(int code, QProcess::ExitStatus status)
{
    QProcess *proc = m_run;
    m_run = nullptr;
    if (proc) {
        m_runBuffer += proc->readAllStandardOutput();
        m_runErr = QByteArray(m_runErr + proc->readAllStandardError()).right(2000);
        proc->deleteLater();
    }
    // Flush a last line without trailing newline.
    const QJsonDocument tail = QJsonDocument::fromJson(m_runBuffer.trimmed());
    m_runBuffer.clear();
    if (tail.isObject()) {
        onRunLine(tail.object());
    }
    if (!m_runFinal) {
        if (m_cancelling) {
            m_lastWasRunError = false;
            setMessage(Tone::Info, i18n("Đã hủy tạo phụ đề."));
        } else {
            m_lastWasRunError = true;
            QString text = status == QProcess::CrashExit ? i18n("Dịch vụ AI dừng bất ngờ.") : i18n("Dịch vụ AI dừng bất ngờ (mã %1).", code);
            const QString detail = QString::fromUtf8(m_runErr).trimmed().section(QLatin1Char('\n'), -1);
            if (!detail.isEmpty()) {
                text += QStringLiteral("\n") + detail;
            }
            setMessage(Tone::Error, text, i18n("Thử lại"));
        }
    }
    m_cancelling = false;
    // Revision changed after the run; read it again (quietly, the final message stays) so a second
    // run is not rejected as stale.
    m_keepMessage = true;
    updateState();
    refreshStatus();
}

void SubtitleDialog::cancelRun()
{
    if (!m_run || m_cancelling) {
        return;
    }
    m_cancelling = true;
    m_run->write("cancel\n");
    setMessage(Tone::Busy, i18n("Đang hủy, chờ bước hiện tại xong..."));
    m_bar->setValue(-1);
    updateState();
}

void SubtitleDialog::messageAction()
{
    if (m_run) {
        return;
    }
    m_lastWasRunError = false;
    m_keepMessage = false;
    refreshStatus();
}

void SubtitleDialog::updateState()
{
    const bool running = m_run != nullptr;
    const bool hasSource = m_source->count() > 0;
    for (QWidget *w : {static_cast<QWidget *>(m_source), static_cast<QWidget *>(m_track)}) {
        w->setEnabled(!running && hasSource);
    }
    m_language->setEnabled(!running);
    m_zone->setEnabled(!running && m_zoneAvailable);
    m_device->setEnabled(!running);
    m_pause->setEnabled(!running);
    m_replace->setEnabled(!running);
    // Model selection never depends on project state.
    m_modelButton->setEnabled(!running);
    m_messageButton->setEnabled(!running && !m_status);

    if (running) {
        m_submit->setText(m_cancelling ? i18n("Đang hủy") : i18n("Hủy"));
        m_submit->setIconName(QStringLiteral("x"));
        m_submit->setEnabled(!m_cancelling);
    } else {
        m_submit->setText(i18n("Tạo phụ đề"));
        m_submit->setIconName(QStringLiteral("captions"));
        m_submit->setEnabled(!m_status && m_statusOk && m_saved && hasSource && !m_modelId.isEmpty());
    }
    QString tip;
    if (!running) {
        if (!m_statusOk) {
            tip = i18n("Chưa đọc được dự án đang mở.");
        } else if (!m_saved) {
            tip = i18n("Lưu dự án (Ctrl+S) trước.");
        } else if (!hasSource) {
            tip = i18n("Timeline chưa có bản ghi nào.");
        } else if (m_modelId.isEmpty()) {
            tip = i18n("Chọn mô hình nhận dạng trước.");
        }
    }
    m_submit->setToolTip(tip);
    m_submit->updateGeometry();
}

void SubtitleDialog::keyPressEvent(QKeyEvent *event)
{
    if ((event->key() == Qt::Key_Return || event->key() == Qt::Key_Enter) && event->modifiers() == Qt::NoModifier) {
        QWidget *focus = focusWidget();
        if (auto *button = qobject_cast<QAbstractButton *>(focus)) {
            button->click();
            return;
        }
        if (!qobject_cast<QComboBox *>(focus) && m_submit->isEnabled() && !m_run) {
            m_submit->click();
            return;
        }
    }
    if (event->key() == Qt::Key_Escape) {
        hide();
        return;
    }
    QDialog::keyPressEvent(event);
}

void SubtitleDialog::changeEvent(QEvent *event)
{
    QDialog::changeEvent(event);
    // Project may change while the window sits in the background: re-read on activation (throttled).
    if (event->type() == QEvent::ActivationChange && isActiveWindow() && !m_run && !m_status
        && (!m_lastRefresh.isValid() || m_lastRefresh.elapsed() > 3000)) {
        refreshStatus();
    }
}

void SubtitleDialog::showEvent(QShowEvent *event)
{
    QDialog::showEvent(event);
    if (!m_run && !m_status && (!m_lastRefresh.isValid() || m_lastRefresh.elapsed() > 1000)) {
        refreshStatus();
    }
}

} // namespace

void showSubtitleDialog(QWidget *mainWindow)
{
    // SubtitleDialog has no Q_OBJECT (no moc needed): find it by its unique object name.
    SubtitleDialog *dialog = nullptr;
    if (mainWindow) {
        dialog = static_cast<SubtitleDialog *>(mainWindow->findChild<QDialog *>(QLatin1String(kObjectName), Qt::FindDirectChildrenOnly));
    }
    if (!dialog) {
        dialog = new SubtitleDialog(mainWindow);
    } else if (dialog->isVisible()) {
        dialog->refreshStatus();
    }
    dialog->showNormal();
    dialog->raise();
    dialog->activateWindow();
}

} // namespace ContextCut
