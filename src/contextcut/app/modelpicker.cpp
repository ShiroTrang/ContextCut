// SPDX-FileCopyrightText: 2026 ContextCut contributors
// SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL

#include "modelpicker.h"
#include "setupbackend.h"

#include <QAbstractButton>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QFontDatabase>
#include <QFrame>
#include <QGridLayout>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QHash>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeyEvent>
#include <QLabel>
#include <QPainter>
#include <QPainterPath>
#include <QPointer>
#include <QProcess>
#include <QProcessEnvironment>
#include <QProgressBar>
#include <QPushButton>
#include <QScreen>
#include <QScrollArea>
#include <QStyle>
#include <QSvgRenderer>
#include <QTimer>
#include <QToolButton>
#include <QVBoxLayout>

#include <algorithm>
#include <utility>

namespace ContextCut {

namespace {

// Figma 43:2 palette.
constexpr QRgb kBg = 0xff1b1e23;
constexpr QRgb kDark = 0xff131519;
constexpr QRgb kSoft = 0xff292e36;
constexpr QRgb kSelected = 0xff193a32;
constexpr QRgb kInk = 0xffeff2f4;
constexpr QRgb kMuted = 0xffa7b1bb;
constexpr QRgb kMint = 0xff3ddc97;
constexpr QRgb kAmber = 0xffffbd57;
constexpr QRgb kRed = 0xffff8885;
constexpr QRgb kWhite = 0xffffffff;

constexpr int kLeftWidth = 324;
constexpr int kRowHeight = 66;
constexpr int kMargin = 24;

const QString kObjectName = QStringLiteral("ContextCutModelPicker");

QString hex(QRgb c)
{
    return QColor(c).name();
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

QFont uiFont(int px, QFont::Weight weight = QFont::Medium)
{
    QFont font;
    font.setFamilies({QStringLiteral("Be Vietnam Pro"), QStringLiteral("Segoe UI")});
    font.setPixelSize(px);
    font.setWeight(weight);
    font.setStyleStrategy(QFont::PreferAntialias);
    return font;
}

// Black-stroke SVG recoloured to @p color at the target device pixel ratio.
QPixmap modelIcon(const QString &name, QRgb color, int size, qreal dpr)
{
    static QHash<QString, QPixmap> cache;
    const QString key = QStringLiteral("%1|%2|%3|%4").arg(name).arg(color).arg(size).arg(dpr);
    const auto it = cache.constFind(key);
    if (it != cache.constEnd()) {
        return it.value();
    }
    const int px = qMax(1, qRound(size * dpr));
    QImage image(px, px, QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    QSvgRenderer renderer(QStringLiteral(":/contextcut/model/%1.svg").arg(name));
    if (renderer.isValid()) {
        QPainter p(&image);
        p.setRenderHint(QPainter::Antialiasing);
        renderer.render(&p, QRectF(0, 0, px, px));
        p.setCompositionMode(QPainter::CompositionMode_SourceIn);
        p.fillRect(image.rect(), QColor(color));
    }
    image.setDevicePixelRatio(dpr);
    QPixmap pixmap = QPixmap::fromImage(image);
    cache.insert(key, pixmap);
    return pixmap;
}

QRgb levelColor(const QString &level)
{
    if (level == QLatin1String("ok")) {
        return kMint;
    }
    if (level == QLatin1String("warn")) {
        return kAmber;
    }
    if (level == QLatin1String("bad")) {
        return kRed;
    }
    return kMuted;
}

QString levelIcon(const QString &level)
{
    if (level == QLatin1String("ok")) {
        return QStringLiteral("circle-check");
    }
    if (level == QLatin1String("warn")) {
        return QStringLiteral("triangle-alert");
    }
    if (level == QLatin1String("bad")) {
        return QStringLiteral("circle-x");
    }
    return QStringLiteral("info");
}

QString str(const QJsonObject &o, const char *key)
{
    return o.value(QLatin1String(key)).toString();
}

bool flag(const QJsonObject &o, const char *key)
{
    return o.value(QLatin1String(key)).toBool();
}

QLabel *makeLabel(const QString &text, int px, QFont::Weight weight, QRgb color, QWidget *parent = nullptr)
{
    auto *label = new QLabel(text, parent);
    label->setFont(uiFont(px, weight));
    label->setStyleSheet(QStringLiteral("color:%1;background:transparent;").arg(hex(color)));
    label->setTextFormat(Qt::PlainText);
    return label;
}

void setLabelColor(QLabel *label, QRgb color)
{
    label->setStyleSheet(QStringLiteral("color:%1;background:transparent;").arg(hex(color)));
}

void clearLayout(QLayout *layout)
{
    while (QLayoutItem *item = layout->takeAt(0)) {
        if (QWidget *w = item->widget()) {
            w->deleteLater();
        } else if (QLayout *child = item->layout()) {
            clearLayout(child);
        }
        delete item;
    }
}

struct RowStatus {
    QString text;
    QRgb color;
};

RowStatus statusOf(const QJsonObject &model, bool isDefault)
{
    const bool installed = flag(model, "installed");
    if (installed && !flag(model, "can_select")) {
        return {QStringLiteral("Chưa dùng được"), kRed};
    }
    if (isDefault) {
        return {QStringLiteral("Mặc định"), kMint};
    }
    if (installed) {
        return {QStringLiteral("Đã cài"), kMint};
    }
    return {QStringLiteral("Chưa tải"), kMuted};
}

// SVG icon that re-renders for the current screen's DPI.
class IconView : public QWidget
{
public:
    IconView(const QString &name, QRgb color, int size, QWidget *parent = nullptr)
        : QWidget(parent)
        , m_name(name)
        , m_color(color)
        , m_size(size)
    {
        setFixedSize(size, size);
        setAttribute(Qt::WA_TranslucentBackground);
    }
    void set(const QString &name, QRgb color)
    {
        m_name = name;
        m_color = color;
        update();
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        p.drawPixmap(0, 0, modelIcon(m_name, m_color, m_size, devicePixelRatioF()));
    }

private:
    QString m_name;
    QRgb m_color;
    int m_size;
};

// Single-line label that elides instead of growing; full text in the tooltip.
class ElideLabel : public QLabel
{
public:
    explicit ElideLabel(QWidget *parent = nullptr)
        : QLabel(parent)
    {
        setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
        setTextFormat(Qt::PlainText);
    }
    void setFullText(const QString &text)
    {
        m_full = text;
        setToolTip(text);
        setAccessibleName(text);
        refit();
    }

protected:
    void resizeEvent(QResizeEvent *event) override
    {
        QLabel::resizeEvent(event);
        refit();
    }

private:
    void refit() { setText(fontMetrics().elidedText(m_full, Qt::ElideRight, qMax(0, width()))); }
    QString m_full;
};

class ModelRow : public QAbstractButton
{
public:
    explicit ModelRow(QWidget *parent)
        : QAbstractButton(parent)
    {
        setCheckable(true);
        setAutoExclusive(false);
        setFixedHeight(kRowHeight);
        setFocusPolicy(Qt::StrongFocus);
        setCursor(Qt::PointingHandCursor);
        setAttribute(Qt::WA_Hover);
    }
    void setModel(const QJsonObject &model, bool isDefault)
    {
        m_model = model;
        m_default = isDefault;
        const RowStatus status = statusOf(model, isDefault);
        setAccessibleName(QStringLiteral("%1, %2, %3, %4").arg(str(model, "name"), str(model, "language"), str(model, "size"), status.text));
        update();
    }
    QString id() const { return str(m_model, "id"); }
    std::function<void(int)> onMove;

    QSize sizeHint() const override { return {kLeftWidth, kRowHeight}; }

protected:
    void keyPressEvent(QKeyEvent *event) override
    {
        if ((event->key() == Qt::Key_Up || event->key() == Qt::Key_Down) && onMove) {
            onMove(event->key() == Qt::Key_Up ? -1 : 1);
            return;
        }
        QAbstractButton::keyPressEvent(event);
    }
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const qreal dpr = devicePixelRatioF();
        const QRectF r = QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5);
        QPainterPath path;
        path.addRoundedRect(r, 10, 10);
        if (isChecked()) {
            p.fillPath(path, QColor(kSelected));
        } else if (underMouse()) {
            p.fillPath(path, QColor(kSoft));
        }
        if (hasFocus()) {
            p.setPen(QPen(QColor(kMint), 1.5));
            p.setBrush(Qt::NoBrush);
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 9, 9);
        }
        const int w = width();
        p.drawPixmap(16, (height() - 20) / 2, modelIcon(isChecked() ? QStringLiteral("circle-dot") : QStringLiteral("circle"), isChecked() ? kMint : kMuted, 20, dpr));

        const int rightW = 92;
        const int textX = 48;
        const int textW = qMax(0, w - textX - 16 - rightW - 8);
        const RowStatus status = statusOf(m_model, m_default);

        p.setFont(uiFont(14, QFont::DemiBold));
        p.setPen(QColor(kInk));
        p.drawText(QRect(textX, 12, textW, 20), Qt::AlignLeft | Qt::AlignVCenter, QFontMetrics(p.font()).elidedText(str(m_model, "name"), Qt::ElideRight, textW));

        p.drawPixmap(textX, 38, modelIcon(QStringLiteral("languages"), kMuted, 14, dpr));
        p.setFont(uiFont(12));
        p.setPen(QColor(kMuted));
        p.drawText(QRect(textX + 20, 35, textW - 20, 20), Qt::AlignLeft | Qt::AlignVCenter,
                   QFontMetrics(p.font()).elidedText(str(m_model, "language"), Qt::ElideRight, textW - 20));

        p.setFont(uiFont(13, QFont::DemiBold));
        p.setPen(QColor(kInk));
        p.drawText(QRect(w - 16 - rightW, 12, rightW, 20), Qt::AlignRight | Qt::AlignVCenter, str(m_model, "size"));
        p.setFont(uiFont(12));
        p.setPen(QColor(status.color));
        p.drawText(QRect(w - 16 - rightW, 35, rightW, 20), Qt::AlignRight | Qt::AlignVCenter, status.text);
    }

private:
    QJsonObject m_model;
    bool m_default{false};
};

class Chip : public QFrame
{
public:
    explicit Chip(QWidget *parent)
        : QFrame(parent)
    {
        setObjectName(QStringLiteral("chip"));
        setFixedHeight(28);
        auto *lay = new QHBoxLayout(this);
        lay->setContentsMargins(10, 0, 12, 0);
        lay->setSpacing(6);
        m_icon = new IconView(QStringLiteral("info"), kMuted, 14, this);
        m_text = makeLabel(QString(), 12, QFont::Medium, kInk, this);
        lay->addWidget(m_icon);
        lay->addWidget(m_text);
    }
    void set(const QString &iconName, QRgb color, const QString &text)
    {
        m_icon->set(iconName, color);
        m_text->setText(text);
        setAccessibleName(text);
    }

private:
    IconView *m_icon;
    QLabel *m_text;
};

class ModelPicker : public QWidget
{
public:
    explicit ModelPicker(QWidget *parent);
    ~ModelPicker() override;
    void setCallback(std::function<void(const QString &, const QString &)> cb) { m_onSelected = std::move(cb); }
    void present();

protected:
    void keyPressEvent(QKeyEvent *event) override
    {
        if (event->key() == Qt::Key_Escape) {
            hide();
            return;
        }
        QWidget::keyPressEvent(event);
    }

private:
    enum class Kind { Status, Download, Select, Directory };
    enum class Action { None, Download, Select, UseDefault, ChooseDir, Retry, Cancel, Busy };

    void buildUi();
    void run(Kind kind, const QStringList &args);
    void readOutput();
    void handleLine(const QByteArray &line);
    void finished(int code, QProcess::ExitStatus status);
    void applyStatus(const QJsonObject &status);
    void rebuildRows();
    void selectRow(const QString &id);
    void moveSelection(int delta);
    void refresh();
    void refreshDetail();
    void chooseDirectory();
    void primaryClicked();
    QJsonObject selectedModel() const;
    bool running() const { return m_process->state() != QProcess::NotRunning; }
    bool runningDownload() const { return running() && m_kind == Kind::Download; }

    std::function<void(const QString &, const QString &)> m_onSelected;
    QProcess *m_process;
    QByteArray m_buffer;
    QByteArray m_stderr;
    Kind m_kind{Kind::Status};
    Kind m_lastKind{Kind::Status};
    QStringList m_lastArgs;
    QJsonObject m_status;
    QString m_selectedId;
    QString m_pendingId;
    QString m_downloadId;
    QString m_error;
    QString m_progressMessage;
    int m_percent{-1};
    bool m_failed{false};
    bool m_cancelled{false};
    bool m_sized{false};
    Action m_action{Action::None};

    ElideLabel *m_tiles[4]{};
    QVBoxLayout *m_rowsLayout{nullptr};
    QList<ModelRow *> m_rows;
    QLabel *m_name{nullptr};
    QLabel *m_desc{nullptr};
    Chip *m_fitChip{nullptr};
    Chip *m_installChip{nullptr};
    QWidget *m_tableBox{nullptr};
    QGridLayout *m_table{nullptr};
    QWidget *m_noteBox{nullptr};
    IconView *m_noteIcon{nullptr};
    QLabel *m_note{nullptr};
    QWidget *m_progressBox{nullptr};
    QLabel *m_progressLabel{nullptr};
    QProgressBar *m_progress{nullptr};
    QWidget *m_errorBox{nullptr};
    QLabel *m_errorLabel{nullptr};
    QLabel *m_source{nullptr};
    QWidget *m_advanced{nullptr};
    QPushButton *m_dirButton{nullptr};
    QPushButton *m_later{nullptr};
    QPushButton *m_background{nullptr};
    QPushButton *m_primary{nullptr};
};

ModelPicker::ModelPicker(QWidget *parent)
    : QWidget(parent, Qt::Window | Qt::WindowTitleHint | Qt::WindowSystemMenuHint | Qt::WindowCloseButtonHint)
    , m_process(new QProcess(this))
{
    setObjectName(kObjectName);
    setWindowTitle(QStringLiteral("Mô hình phụ đề AI"));
    setAttribute(Qt::WA_DeleteOnClose, parent == nullptr);
    m_process->setProcessChannelMode(QProcess::SeparateChannels);
    connect(m_process, &QProcess::readyReadStandardOutput, this, [this]() { readOutput(); });
    connect(m_process, &QProcess::readyReadStandardError, this, [this]() {
        m_stderr += m_process->readAllStandardError();
        if (m_stderr.size() > 8192) {
            m_stderr = m_stderr.right(8192);
        }
    });
    connect(m_process, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) { finished(code, status); });
    connect(m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error != QProcess::FailedToStart) {
            return; // finished() reports crashes
        }
        m_failed = true;
        m_cancelled = false;
        m_error = QStringLiteral("Không chạy được Python của ContextCut (%1).").arg(m_process->errorString());
        refresh();
    });
    buildUi();
    refresh();
}

ModelPicker::~ModelPicker()
{
    m_process->disconnect(this);
    if (m_process->state() != QProcess::NotRunning) {
        m_process->kill();
        m_process->waitForFinished(2000);
    }
}

void ModelPicker::buildUi()
{
    QPalette pal = palette();
    pal.setColor(QPalette::Window, QColor(kBg));
    pal.setColor(QPalette::WindowText, QColor(kInk));
    setPalette(pal);
    setAutoFillBackground(true);
    setStyleSheet(QStringLiteral(
                      "#tile,#panel{background:%1;border:none;border-radius:12px;}"
                      "#chip{background:%2;border:none;border-radius:14px;}"
                      "#badge{background:%3;border:none;border-radius:10px;}"
                      "QPushButton{background:%2;color:%4;border:2px solid transparent;border-radius:19px;padding:0 18px;min-height:34px;}"
                      "QPushButton:hover{background:#313843;}"
                      "QPushButton:pressed{background:#22272e;}"
                      "QPushButton:focus{border-color:%5;}"
                      "QPushButton:disabled{color:#6f7882;}"
                      "QPushButton#primary{background:#107254;color:%6;}"
                      "QPushButton#primary:hover{background:#148a63;}"
                      "QPushButton#primary:pressed{background:#0d6146;}"
                      "QPushButton#primary:disabled{background:#1f3a31;color:#8fa59b;}"
                      "QPushButton#link{background:transparent;color:%7;padding:0 8px;text-align:left;}"
                      "QPushButton#link:hover{background:%2;}"
                      "QToolButton{background:transparent;border:2px solid transparent;border-radius:16px;}"
                      "QToolButton:hover{background:%2;}"
                      "QToolButton:focus{border-color:%5;}"
                      "QProgressBar{background:%2;border:none;border-radius:3px;}"
                      "QProgressBar::chunk{background:%5;border-radius:3px;}"
                      "QScrollArea{background:transparent;border:none;}")
                      .arg(hex(kDark), hex(kSoft), hex(kSelected), hex(kInk), hex(kMint), hex(kWhite), hex(kMuted)));

    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->setSpacing(0);

    auto *scroll = new QScrollArea(this);
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->viewport()->setAutoFillBackground(false);
    auto *content = new QWidget(scroll);
    content->setAutoFillBackground(false);
    content->setMinimumWidth(860);
    scroll->setWidget(content);
    outer->addWidget(scroll, 1);

    auto *lay = new QVBoxLayout(content);
    lay->setContentsMargins(kMargin, kMargin, kMargin, 8);
    lay->setSpacing(20);

    // Header
    auto *header = new QHBoxLayout;
    header->setSpacing(14);
    auto *badge = new QFrame(content);
    badge->setObjectName(QStringLiteral("badge"));
    badge->setFixedSize(40, 40);
    auto *badgeLay = new QHBoxLayout(badge);
    badgeLay->setContentsMargins(0, 0, 0, 0);
    badgeLay->addWidget(new IconView(QStringLiteral("captions"), kMint, 22, badge), 0, Qt::AlignCenter);
    header->addWidget(badge, 0, Qt::AlignTop);
    auto *titles = new QVBoxLayout;
    titles->setSpacing(2);
    titles->addWidget(makeLabel(QStringLiteral("Mô hình phụ đề AI"), 18, QFont::DemiBold, kInk, content));
    titles->addWidget(makeLabel(QStringLiteral("Nhận dạng giọng nói ngay trên máy. Chỉ tải khi bạn xác nhận."), 13, QFont::Medium, kMuted, content));
    header->addLayout(titles, 1);
    auto *close = new QToolButton(content);
    close->setFixedSize(32, 32);
    close->setIcon(QIcon(modelIcon(QStringLiteral("x"), kMuted, 18, devicePixelRatioF())));
    close->setIconSize(QSize(18, 18));
    close->setAccessibleName(QStringLiteral("Đóng"));
    close->setToolTip(QStringLiteral("Đóng"));
    connect(close, &QToolButton::clicked, this, &QWidget::hide);
    header->addWidget(close, 0, Qt::AlignTop);
    lay->addLayout(header);

    // Hardware tiles
    auto *tiles = new QHBoxLayout;
    tiles->setSpacing(12);
    const char *icons[4] = {"monitor", "memory-stick", "hard-drive", "cpu"};
    const QString labels[4] = {QStringLiteral("GPU"), QStringLiteral("RAM"), QStringLiteral("Ổ đĩa"), QStringLiteral("CPU")};
    for (int i = 0; i < 4; ++i) {
        auto *tile = new QFrame(content);
        tile->setObjectName(QStringLiteral("tile"));
        tile->setFixedHeight(58);
        auto *tl = new QHBoxLayout(tile);
        tl->setContentsMargins(14, 0, 14, 0);
        tl->setSpacing(10);
        tl->addWidget(new IconView(QLatin1String(icons[i]), kMuted, 20, tile));
        auto *col = new QVBoxLayout;
        col->setSpacing(1);
        col->setContentsMargins(0, 9, 0, 9);
        col->addWidget(makeLabel(labels[i], 11, QFont::Medium, kMuted, tile));
        m_tiles[i] = new ElideLabel(tile);
        m_tiles[i]->setFont(uiFont(13, QFont::DemiBold));
        setLabelColor(m_tiles[i], kInk);
        m_tiles[i]->setFullText(QStringLiteral("Đang kiểm tra"));
        col->addWidget(m_tiles[i]);
        tl->addLayout(col, 1);
        tiles->addWidget(tile, 1);
    }
    lay->addLayout(tiles);

    // Body
    auto *body = new QHBoxLayout;
    body->setSpacing(24);
    auto *left = new QWidget(content);
    left->setFixedWidth(kLeftWidth);
    auto *leftLay = new QVBoxLayout(left);
    leftLay->setContentsMargins(0, 0, 0, 0);
    leftLay->setSpacing(8);
    leftLay->addWidget(makeLabel(QStringLiteral("Mô hình"), 13, QFont::DemiBold, kMuted, left));
    m_rowsLayout = new QVBoxLayout;
    m_rowsLayout->setSpacing(4);
    leftLay->addLayout(m_rowsLayout);
    m_advanced = new QWidget(left);
    auto *advanced = new QVBoxLayout(m_advanced);
    advanced->setContentsMargins(0, 10, 0, 0);
    advanced->setSpacing(6);
    advanced->addWidget(makeLabel(QStringLiteral("Xử lý nâng cao · Dự kiến"), 13, QFont::DemiBold, kMuted, m_advanced));
    advanced->addWidget(makeLabel(QStringLiteral("Tách giọng khỏi nhạc nền"), 12, QFont::Medium, kMuted, m_advanced));
    advanced->addWidget(makeLabel(QStringLiteral("Căn mốc từng từ bằng CTC"), 12, QFont::Medium, kMuted, m_advanced));
    leftLay->addWidget(m_advanced);
    leftLay->addStretch(1);
    body->addWidget(left, 0);

    auto *panel = new QFrame(content);
    panel->setObjectName(QStringLiteral("panel"));
    auto *pl = new QVBoxLayout(panel);
    pl->setContentsMargins(20, 20, 20, 20);
    pl->setSpacing(12);
    m_name = makeLabel(QString(), 18, QFont::DemiBold, kInk, panel);
    m_name->setWordWrap(true);
    pl->addWidget(m_name);
    m_desc = makeLabel(QString(), 13, QFont::Medium, kMuted, panel);
    m_desc->setWordWrap(true);
    pl->addWidget(m_desc);
    auto *chips = new QHBoxLayout;
    chips->setSpacing(8);
    m_fitChip = new Chip(panel);
    m_installChip = new Chip(panel);
    chips->addWidget(m_fitChip);
    chips->addWidget(m_installChip);
    chips->addStretch(1);
    pl->addLayout(chips);

    m_tableBox = new QWidget(panel);
    m_table = new QGridLayout(m_tableBox);
    m_table->setContentsMargins(0, 6, 0, 0);
    m_table->setHorizontalSpacing(16);
    m_table->setVerticalSpacing(12);
    m_table->setColumnStretch(0, 4);
    m_table->setColumnStretch(1, 3);
    m_table->setColumnStretch(2, 3);
    pl->addWidget(m_tableBox);

    m_noteBox = new QWidget(panel);
    auto *nl = new QHBoxLayout(m_noteBox);
    nl->setContentsMargins(0, 4, 0, 0);
    nl->setSpacing(8);
    m_noteIcon = new IconView(QStringLiteral("info"), kMuted, 16, m_noteBox);
    nl->addWidget(m_noteIcon, 0, Qt::AlignTop);
    m_note = makeLabel(QString(), 12, QFont::Medium, kMuted, m_noteBox);
    m_note->setWordWrap(true);
    nl->addWidget(m_note, 1);
    pl->addWidget(m_noteBox);

    m_progressBox = new QWidget(panel);
    auto *prl = new QVBoxLayout(m_progressBox);
    prl->setContentsMargins(0, 4, 0, 0);
    prl->setSpacing(6);
    m_progressLabel = makeLabel(QString(), 12, QFont::Medium, kInk, m_progressBox);
    m_progressLabel->setWordWrap(true);
    prl->addWidget(m_progressLabel);
    m_progress = new QProgressBar(m_progressBox);
    m_progress->setFixedHeight(6);
    m_progress->setTextVisible(false);
    m_progress->setAccessibleName(QStringLiteral("Tiến độ tải mô hình"));
    prl->addWidget(m_progress);
    pl->addWidget(m_progressBox);

    m_errorBox = new QWidget(panel);
    auto *el = new QHBoxLayout(m_errorBox);
    el->setContentsMargins(0, 4, 0, 0);
    el->setSpacing(8);
    el->addWidget(new IconView(QStringLiteral("circle-x"), kRed, 16, m_errorBox), 0, Qt::AlignTop);
    m_errorLabel = makeLabel(QString(), 12, QFont::Medium, kRed, m_errorBox);
    m_errorLabel->setWordWrap(true);
    m_errorLabel->setTextInteractionFlags(Qt::TextSelectableByMouse);
    el->addWidget(m_errorLabel, 1);
    pl->addWidget(m_errorBox);
    pl->addStretch(1);
    body->addWidget(panel, 1);
    lay->addLayout(body, 1);

    // Footer (outside the scroll area so actions stay visible)
    auto *footer = new QWidget(this);
    auto *fl = new QHBoxLayout(footer);
    fl->setContentsMargins(kMargin, 12, kMargin, 20);
    fl->setSpacing(10);
    m_source = makeLabel(QString(), 12, QFont::Medium, kMuted, footer);
    m_source->setTextInteractionFlags(Qt::TextSelectableByMouse);
    fl->addWidget(m_source);
    m_dirButton = new QPushButton(footer);
    m_dirButton->setObjectName(QStringLiteral("link"));
    m_dirButton->setFont(uiFont(12));
    m_dirButton->setIcon(QIcon(modelIcon(QStringLiteral("folder-open"), kMuted, 16, devicePixelRatioF())));
    m_dirButton->setIconSize(QSize(16, 16));
    m_dirButton->setMaximumWidth(320);
    connect(m_dirButton, &QPushButton::clicked, this, [this]() { chooseDirectory(); });
    fl->addWidget(m_dirButton);
    fl->addStretch(1);
    m_later = new QPushButton(QStringLiteral("Để sau"), footer);
    m_later->setFont(uiFont(13, QFont::DemiBold));
    connect(m_later, &QPushButton::clicked, this, &QWidget::hide);
    fl->addWidget(m_later);
    m_background = new QPushButton(QStringLiteral("Chạy nền"), footer);
    m_background->setFont(uiFont(13, QFont::DemiBold));
    m_background->setToolTip(QStringLiteral("Ẩn cửa sổ, việc tải vẫn tiếp tục. Mở lại để xem tiến độ."));
    connect(m_background, &QPushButton::clicked, this, &QWidget::hide);
    fl->addWidget(m_background);
    m_primary = new QPushButton(footer);
    m_primary->setObjectName(QStringLiteral("primary"));
    m_primary->setFont(uiFont(13, QFont::DemiBold));
    m_primary->setDefault(true);
    connect(m_primary, &QPushButton::clicked, this, [this]() { primaryClicked(); });
    fl->addWidget(m_primary);
    outer->addWidget(footer);
}

void ModelPicker::present()
{
    if (!m_sized) {
        m_sized = true;
        QWidget *anchor = parentWidget();
        QScreen *screen = anchor ? anchor->screen() : QGuiApplication::primaryScreen();
        const QRect avail = screen ? screen->availableGeometry() : QRect(0, 0, 1280, 800);
        const QSize size(qMin(980, avail.width() - 48), qMin(640, avail.height() - 48));
        resize(size);
        const QPoint center = anchor ? anchor->frameGeometry().center() : avail.center();
        QRect geo(QPoint(), size);
        geo.moveCenter(center);
        geo.moveLeft(qBound(avail.left(), geo.left(), qMax(avail.left(), avail.right() - geo.width())));
        geo.moveTop(qBound(avail.top(), geo.top(), qMax(avail.top(), avail.bottom() - geo.height())));
        move(geo.topLeft());
    }
    show();
    raise();
    activateWindow();
    if (!running()) {
        run(Kind::Status, {QStringLiteral("status")});
    }
}

void ModelPicker::run(Kind kind, const QStringList &args)
{
    if (running()) {
        return;
    }
    m_lastKind = kind;
    m_lastArgs = args;
    m_error.clear();
    m_failed = false;
    m_cancelled = false;
    m_buffer.clear();
    m_stderr.clear();
    if (kind == Kind::Download) {
        m_percent = -1;
        m_progressMessage = QStringLiteral("Đang chuẩn bị tải");
    }
    const QString dir = SetupBackend::projectDir();
    const QString python = dir + QStringLiteral("/.venv/Scripts/python.exe");
    if (dir.isEmpty() || !QFileInfo::exists(python)) {
        m_failed = true;
        m_error = QStringLiteral("Chưa có môi trường Python của ContextCut. Mở Thiết lập lần đầu để cài lại rồi thử lại.");
        refresh();
        return;
    }
    m_kind = kind;
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("PYTHONUTF8"), QStringLiteral("1"));
    env.insert(QStringLiteral("PYTHONIOENCODING"), QStringLiteral("utf-8"));
    env.insert(QStringLiteral("PYTHONUNBUFFERED"), QStringLiteral("1"));
    m_process->setProcessEnvironment(env);
    m_process->setWorkingDirectory(dir);
    m_process->setProgram(python);
    m_process->setArguments(QStringList{QStringLiteral("-X"), QStringLiteral("utf8"), QStringLiteral("-m"), QStringLiteral("contextcut_ai.model_manager")} + args);
    m_process->start(QIODevice::ReadOnly);
    refresh();
}

void ModelPicker::readOutput()
{
    m_buffer += m_process->readAllStandardOutput();
    qsizetype nl;
    while ((nl = m_buffer.indexOf('\n')) >= 0) {
        const QByteArray line = m_buffer.left(nl).trimmed();
        m_buffer.remove(0, nl + 1);
        if (!line.isEmpty()) {
            handleLine(line);
        }
    }
}

void ModelPicker::handleLine(const QByteArray &line)
{
    QJsonParseError err{};
    const QJsonDocument doc = QJsonDocument::fromJson(line, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        return; // stray log lines are ignored
    }
    const QJsonObject obj = doc.object();
    const QString type = str(obj, "type");
    if (type == QLatin1String("status")) {
        applyStatus(obj);
    } else if (type == QLatin1String("progress")) {
        const int percent = obj.value(QLatin1String("percent")).toInt(-1);
        m_percent = (percent < 0 || percent > 100) ? -1 : percent;
        m_progressMessage = str(obj, "message");
        refresh();
    } else if (type == QLatin1String("error")) {
        m_error = str(obj, "message");
    }
}

void ModelPicker::finished(int code, QProcess::ExitStatus status)
{
    readOutput();
    if (!m_buffer.trimmed().isEmpty()) {
        handleLine(m_buffer.trimmed());
    }
    m_buffer.clear();
    const Kind kind = m_kind;
    if (m_cancelled) {
        m_cancelled = false;
        m_downloadId.clear();
        m_error.clear();
        // Re-read state after the child is gone so partial downloads are not shown as installed.
        QTimer::singleShot(0, this, [this]() { run(Kind::Status, {QStringLiteral("status")}); });
        refresh();
        return;
    }
    if (status != QProcess::NormalExit || code != 0) {
        m_failed = true;
        if (m_error.isEmpty()) {
            const QList<QByteArray> lines = m_stderr.trimmed().split('\n');
            const QString last = lines.isEmpty() ? QString() : QString::fromUtf8(lines.last()).trimmed();
            m_error = last.isEmpty() ? QStringLiteral("Trình quản lý mô hình dừng với mã %1.").arg(code) : last;
        }
        refresh();
        return;
    }
    if (kind == Kind::Download) {
        m_downloadId.clear();
    }
    if (kind == Kind::Select && !m_pendingId.isEmpty()) {
        const QString id = std::exchange(m_pendingId, QString());
        if (str(m_status, "default") == id) {
            QString name = id;
            for (const QJsonValue &v : m_status.value(QLatin1String("models")).toArray()) {
                if (str(v.toObject(), "id") == id) {
                    name = str(v.toObject(), "name");
                }
            }
            refresh();
            hide();
            if (auto cb = m_onSelected) {
                cb(id, name);
            }
            return;
        }
    }
    refresh();
}

void ModelPicker::applyStatus(const QJsonObject &status)
{
    m_status = status;
    const QJsonObject machine = status.value(QLatin1String("machine")).toObject();
    const char *keys[4] = {"gpu", "ram", "disk", "cpu"};
    for (int i = 0; i < 4; ++i) {
        const QString value = str(machine, keys[i]);
        QString summary = value;
        if (i == 0) {
            summary.remove(QStringLiteral("NVIDIA GeForce ")).remove(QStringLiteral(" Laptop GPU"));
            summary.replace(QStringLiteral(" GB VRAM"), QStringLiteral(" GB"));
            summary = summary.section(QStringLiteral(" · "), 0, 1);
        } else if (i == 3) {
            summary = summary.section(QStringLiteral(" · "), 0, 0).section(QStringLiteral(" @ "), 0, 0);
            summary = summary.section(QStringLiteral(" Gen "), -1);
            summary.replace(QStringLiteral("Intel(R) Core(TM) "), QStringLiteral("Intel "));
        }
        m_tiles[i]->setFullText(summary.isEmpty() ? QStringLiteral("Không rõ") : summary);
        if (!value.isEmpty()) {
            m_tiles[i]->setToolTip(value);
            m_tiles[i]->setAccessibleName(value);
        }
    }
    rebuildRows();
    refresh();
}

void ModelPicker::rebuildRows()
{
    const QJsonArray models = m_status.value(QLatin1String("models")).toArray();
    const QString def = str(m_status, "default");
    bool keep = false;
    for (const QJsonValue &v : models) {
        keep = keep || str(v.toObject(), "id") == m_selectedId;
    }
    if (!keep) {
        m_selectedId = def;
        if (m_selectedId.isEmpty() && !models.isEmpty()) {
            m_selectedId = str(models.first().toObject(), "id");
        }
    }
    // Reuse rows when the list keeps its shape so focus survives a refresh.
    if (m_rows.size() != models.size()) {
        const bool hadFocus = std::any_of(m_rows.cbegin(), m_rows.cend(), [](ModelRow *r) { return r->hasFocus(); });
        clearLayout(m_rowsLayout);
        m_rows.clear();
        for (int i = 0; i < models.size(); ++i) {
            auto *row = new ModelRow(this);
            row->onMove = [this](int delta) { moveSelection(delta); };
            connect(row, &QAbstractButton::clicked, this, [this, row]() { selectRow(row->id()); });
            m_rowsLayout->addWidget(row);
            m_rows.append(row);
        }
        if (hadFocus && !m_rows.isEmpty()) {
            m_rows.first()->setFocus();
        }
    }
    for (int i = 0; i < models.size(); ++i) {
        const QJsonObject model = models.at(i).toObject();
        m_rows[i]->setModel(model, !def.isEmpty() && str(model, "id") == def);
        m_rows[i]->setChecked(str(model, "id") == m_selectedId);
    }
}

void ModelPicker::selectRow(const QString &id)
{
    m_selectedId = id;
    for (ModelRow *row : std::as_const(m_rows)) {
        row->setChecked(row->id() == id);
        if (row->id() == id && !row->hasFocus() && isActiveWindow()) {
            row->setFocus();
        }
    }
    if (!running()) {
        m_failed = false; // an error belongs to the previous choice
        m_error.clear();
    }
    refresh();
}

void ModelPicker::moveSelection(int delta)
{
    int index = -1;
    for (int i = 0; i < m_rows.size(); ++i) {
        if (m_rows.at(i)->id() == m_selectedId) {
            index = i;
        }
    }
    const int next = qBound(0, index + delta, int(m_rows.size()) - 1);
    if (next >= 0 && next < m_rows.size()) {
        selectRow(m_rows.at(next)->id());
    }
}

QJsonObject ModelPicker::selectedModel() const
{
    for (const QJsonValue &v : m_status.value(QLatin1String("models")).toArray()) {
        if (str(v.toObject(), "id") == m_selectedId) {
            return v.toObject();
        }
    }
    return {};
}

void ModelPicker::refresh()
{
    refreshDetail();
    const QJsonObject model = selectedModel();
    const QString def = str(m_status, "default");
    const QString directory = str(m_status.value(QLatin1String("machine")).toObject(), "directory");

    const QString source = str(model, "source");
    m_source->setText(source.isEmpty() ? QString() : QStringLiteral("Nguồn: %1").arg(source));
    m_source->setVisible(!source.isEmpty());
    const QString dirText = directory.isEmpty() ? QStringLiteral("Chọn nơi lưu mô hình") : QStringLiteral("Lưu tại: %1").arg(QDir::toNativeSeparators(directory));
    m_dirButton->setText(m_dirButton->fontMetrics().elidedText(dirText, Qt::ElideMiddle, 280));
    m_dirButton->setToolTip(QStringLiteral("%1\nChỉ áp dụng cho lần tải mới. Mô hình đã tải vẫn dùng được.").arg(dirText));
    m_dirButton->setAccessibleName(dirText);
    m_dirButton->setEnabled(!running() && !m_status.isEmpty());

    m_background->setVisible(runningDownload());

    bool diskBlocked = false;
    for (const QJsonValue &v : model.value(QLatin1String("rows")).toArray()) {
        const QJsonObject row = v.toObject();
        const QString label = str(row, "label");
        if (str(row, "level") == QLatin1String("bad")
            && (label.contains(QStringLiteral("đĩa"), Qt::CaseInsensitive) || label.contains(QStringLiteral("dung lượng"), Qt::CaseInsensitive))) {
            diskBlocked = true;
        }
    }

    if (runningDownload()) {
        m_action = Action::Cancel;
    } else if (running()) {
        m_action = Action::Busy;
    } else if (m_failed) {
        m_action = Action::Retry;
    } else if (model.isEmpty()) {
        m_action = Action::None;
    } else if (flag(model, "installed")) {
        if (!flag(model, "can_select")) {
            m_action = Action::None; // missing libraries: blocked, user may pick another model
        } else {
            m_action = str(model, "id") == def ? Action::UseDefault : Action::Select;
        }
    } else if (flag(model, "can_download")) {
        m_action = Action::Download;
    } else if (diskBlocked) {
        m_action = Action::ChooseDir;
    } else {
        m_action = Action::None;
    }

    QString text;
    switch (m_action) {
    case Action::Download:
        text = QStringLiteral("Tải %1").arg(str(model, "size"));
        if (str(model, "id") == QLatin1String("phowhisper-large")) {
            text = flag(model, "cached_source") ? QStringLiteral("Chuyển đổi") : QStringLiteral("Tải 6,2 GB và chuyển đổi");
        }
        break;
    case Action::Select:
        text = QStringLiteral("Đặt mặc định");
        break;
    case Action::UseDefault:
        text = QStringLiteral("Dùng mô hình này");
        break;
    case Action::ChooseDir:
        text = QStringLiteral("Chọn ổ khác");
        break;
    case Action::Retry:
        text = QStringLiteral("Thử lại");
        break;
    case Action::Cancel:
        text = QStringLiteral("Hủy tải");
        break;
    case Action::Busy:
        text = QStringLiteral("Đang kiểm tra");
        break;
    case Action::None:
        break;
    }
    m_advanced->setVisible(str(model, "id") == QLatin1String("phowhisper-large"));
    m_primary->setText(text);
    m_primary->setVisible(m_action != Action::None);
    m_primary->setEnabled(m_action != Action::Busy);
    m_primary->setObjectName(m_action == Action::Cancel ? QString() : QStringLiteral("primary"));
    m_primary->style()->unpolish(m_primary);
    m_primary->style()->polish(m_primary);
    m_later->setText(runningDownload() ? QStringLiteral("Đóng") : QStringLiteral("Để sau"));
    m_later->setVisible(!runningDownload());
}

void ModelPicker::refreshDetail()
{
    const QJsonObject model = selectedModel();
    const bool loaded = !m_status.isEmpty();
    if (model.isEmpty()) {
        m_name->setText(loaded ? QStringLiteral("Không có mô hình") : QStringLiteral("Đang đọc thông tin máy"));
        m_desc->setText(loaded ? QString() : QStringLiteral("ContextCut đang kiểm tra GPU, RAM và ổ đĩa."));
        m_fitChip->hide();
        m_installChip->hide();
        m_tableBox->hide();
        m_noteBox->hide();
    } else {
        m_name->setText(str(model, "name"));
        const QString description = str(model, "description");
        m_desc->setText(description.isEmpty() ? QStringLiteral("%1, %2").arg(str(model, "language"), str(model, "size")) : description);
        const QString level = str(model, "level");
        const QString fit = str(model, "fit");
        m_fitChip->set(levelIcon(level), levelColor(level), QStringLiteral("Mức phù hợp: %1").arg(fit.isEmpty() ? QStringLiteral("Không rõ") : fit));
        m_fitChip->show();
        const bool installed = flag(model, "installed");
        const bool usable = flag(model, "can_select");
        const bool isDefault = str(m_status, "default") == str(model, "id");
        if (installed && !usable) {
            m_installChip->set(QStringLiteral("circle-x"), kRed, QStringLiteral("Cài đặt: Thiếu thành phần"));
        } else if (installed) {
            m_installChip->set(QStringLiteral("circle-check"), kMint, isDefault ? QStringLiteral("Cài đặt: Đã cài, mặc định") : QStringLiteral("Cài đặt: Đã cài"));
        } else if (runningDownload() && m_downloadId == str(model, "id")) {
            m_installChip->set(QStringLiteral("loader"), kAmber, QStringLiteral("Cài đặt: Đang tải"));
        } else {
            m_installChip->set(QStringLiteral("download"), kMuted, QStringLiteral("Cài đặt: Chưa tải"));
        }
        m_installChip->show();

        clearLayout(m_table);
        const QString heads[3] = {QStringLiteral("Yêu cầu"), QStringLiteral("Máy của bạn"), QStringLiteral("Trạng thái")};
        for (int c = 0; c < 3; ++c) {
            m_table->addWidget(makeLabel(heads[c], 11, QFont::DemiBold, kMuted, m_tableBox), 0, c);
        }
        int r = 1;
        for (const QJsonValue &v : model.value(QLatin1String("rows")).toArray()) {
            const QJsonObject row = v.toObject();
            auto *need = new QWidget(m_tableBox);
            auto *nl = new QVBoxLayout(need);
            nl->setContentsMargins(0, 0, 0, 0);
            nl->setSpacing(1);
            nl->addWidget(makeLabel(str(row, "label"), 11, QFont::Medium, kMuted, need));
            auto *needText = makeLabel(str(row, "need"), 13, QFont::Medium, kInk, need);
            needText->setWordWrap(true);
            nl->addWidget(needText);
            m_table->addWidget(need, r, 0, Qt::AlignTop);
            auto *actual = makeLabel(str(row, "actual"), 13, QFont::Medium, kInk, m_tableBox);
            actual->setWordWrap(true);
            m_table->addWidget(actual, r, 1, Qt::AlignBottom);
            auto *state = new QWidget(m_tableBox);
            auto *sl = new QHBoxLayout(state);
            sl->setContentsMargins(0, 0, 0, 0);
            sl->setSpacing(6);
            const QString lv = str(row, "level");
            sl->addWidget(new IconView(levelIcon(lv), levelColor(lv), 16, state), 0, Qt::AlignTop);
            auto *stateText = makeLabel(str(row, "status"), 13, QFont::Medium, levelColor(lv), state);
            stateText->setWordWrap(true);
            sl->addWidget(stateText, 1);
            state->setAccessibleName(QStringLiteral("%1: %2").arg(str(row, "label"), str(row, "status")));
            m_table->addWidget(state, r, 2, Qt::AlignBottom);
            ++r;
        }
        m_tableBox->setVisible(r > 1);

        const QString note = str(model, "note");
        m_note->setText(note);
        m_noteIcon->set(QStringLiteral("info"), kMuted);
        m_noteBox->setVisible(!note.isEmpty());
    }

    const bool showProgress = runningDownload();
    m_progressBox->setVisible(showProgress);
    if (showProgress) {
        if (m_percent < 0) {
            m_progress->setRange(0, 0);
            m_progressLabel->setText(m_progressMessage);
        } else {
            m_progress->setRange(0, 100);
            m_progress->setValue(m_percent);
            m_progressLabel->setText(QStringLiteral("%1 (%2%)").arg(m_progressMessage).arg(m_percent));
        }
    }
    m_errorBox->setVisible(m_failed && !m_error.isEmpty());
    m_errorLabel->setText(m_error);
}

void ModelPicker::chooseDirectory()
{
    if (running()) {
        return;
    }
    auto *dialog = new QFileDialog(this, QStringLiteral("Chọn thư mục lưu mô hình"));
    dialog->setAttribute(Qt::WA_DeleteOnClose);
    dialog->setFileMode(QFileDialog::Directory);
    dialog->setOption(QFileDialog::ShowDirsOnly, true);
    const QString current = str(m_status.value(QLatin1String("machine")).toObject(), "directory");
    if (!current.isEmpty()) {
        dialog->setDirectory(current);
    }
    connect(dialog, &QFileDialog::fileSelected, this, [this](const QString &path) {
        if (path.isEmpty() || running()) {
            return;
        }
        run(Kind::Directory, {QStringLiteral("directory"), QDir::toNativeSeparators(QDir(path).absolutePath())});
    });
    dialog->open();
}

void ModelPicker::primaryClicked()
{
    const QJsonObject model = selectedModel();
    const QString id = str(model, "id");
    switch (m_action) {
    case Action::Download:
        m_downloadId = id;
        run(Kind::Download, {QStringLiteral("download"), id});
        break;
    case Action::Select:
        m_pendingId = id;
        run(Kind::Select, {QStringLiteral("select"), id});
        break;
    case Action::UseDefault:
        hide();
        if (auto cb = m_onSelected) {
            cb(id, str(model, "name"));
        }
        break;
    case Action::ChooseDir:
        chooseDirectory();
        break;
    case Action::Retry:
        if (m_lastKind == Kind::Download) {
            m_downloadId = m_lastArgs.value(1);
        } else if (m_lastKind == Kind::Select) {
            m_pendingId = m_lastArgs.value(1);
        }
        run(m_lastKind, m_lastArgs.isEmpty() ? QStringList{QStringLiteral("status")} : m_lastArgs);
        break;
    case Action::Cancel:
        if (runningDownload()) {
            m_cancelled = true;
            m_progressMessage = QStringLiteral("Đang hủy");
            m_process->kill();
        }
        break;
    case Action::Busy:
    case Action::None:
        break;
    }
}

} // namespace

void showModelPicker(QWidget *parent, std::function<void(const QString &id, const QString &name)> onSelected)
{
    loadFonts();
    ModelPicker *picker = nullptr;
    if (parent) {
        picker = dynamic_cast<ModelPicker *>(parent->findChild<QWidget *>(kObjectName, Qt::FindDirectChildrenOnly));
    }
    if (!picker) {
        picker = new ModelPicker(parent);
    }
    picker->setCallback(std::move(onSelected));
    picker->present();
}

} // namespace ContextCut
