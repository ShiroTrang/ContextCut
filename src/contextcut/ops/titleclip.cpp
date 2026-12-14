/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "titleclip.h"
#include "bin/projectfolder.h"
#include "bin/projectitemmodel.h"
#include "core.h"

#include <QColor>
#include <QDomDocument>
#include <QFont>
#include <QFontMetricsF>
#include <QRectF>
#include <algorithm>
#include <cmath>
#include <mlt++/MltProducer.h>

namespace ContextCut::TitleClip {

namespace {

struct Look
{
    double sizeRatio;    // font pixel size / frame height
    QString color;       // "r,g,b,a" like TitleDocument::colorToString
    double outlineRatio; // outline width / font size, 0 = none
    int backgroundAlpha; // full-frame black rectangle, -1 = none
};

Look lookFor(TitleStyle style)
{
    switch (style) {
    case TitleStyle::CardBlack:
        return {0.085, QStringLiteral("255,255,255,255"), 0, 255};
    case TitleStyle::CardDim:
        return {0.085, QStringLiteral("255,255,255,255"), 0, 170};
    case TitleStyle::CaptionBottom:
    case TitleStyle::CaptionTop:
        return {0.055, QStringLiteral("255,255,255,255"), 0.08, -1};
    case TitleStyle::CaptionPop:
        return {0.075, QStringLiteral("255,221,0,255"), 0.09, -1};
    }
    return {0.055, QStringLiteral("255,255,255,255"), 0, -1};
}

QDomElement positioned(QDomDocument &doc, const QString &type, int z, double x, double y)
{
    QDomElement item = doc.createElement(QStringLiteral("item"));
    item.setAttribute(QStringLiteral("type"), type);
    item.setAttribute(QStringLiteral("z-index"), z);
    QDomElement position = doc.createElement(QStringLiteral("position"));
    position.setAttribute(QStringLiteral("x"), QString::number(x));
    position.setAttribute(QStringLiteral("y"), QString::number(y));
    QDomElement transform = doc.createElement(QStringLiteral("transform"));
    transform.appendChild(doc.createTextNode(QStringLiteral("1,0,0,0,1,0,0,0,1")));
    position.appendChild(transform);
    item.appendChild(position);
    return item;
}

QDomElement titleRoot(QDomDocument &doc, QSize frame, int duration)
{
    QDomElement root = doc.createElement(QStringLiteral("kdenlivetitle"));
    root.setAttribute(QStringLiteral("width"), frame.width());
    root.setAttribute(QStringLiteral("height"), frame.height());
    root.setAttribute(QStringLiteral("LC_NUMERIC"), QStringLiteral("C"));
    root.setAttribute(QStringLiteral("duration"), duration);
    root.setAttribute(QStringLiteral("out"), duration);
    doc.appendChild(root);
    return root;
}

void finishTitle(QDomElement &root, QSize frame)
{
    QDomDocument doc = root.ownerDocument();
    const QString rect = QStringLiteral("0,0,%1,%2").arg(frame.width()).arg(frame.height());
    QDomElement startViewport = doc.createElement(QStringLiteral("startviewport"));
    startViewport.setAttribute(QStringLiteral("rect"), rect);
    root.appendChild(startViewport);
    QDomElement endViewport = doc.createElement(QStringLiteral("endviewport"));
    endViewport.setAttribute(QStringLiteral("rect"), rect);
    root.appendChild(endViewport);
    QDomElement background = doc.createElement(QStringLiteral("background"));
    background.setAttribute(QStringLiteral("color"), QStringLiteral("0,0,0,0"));
    root.appendChild(background);
}

void addRect(QDomElement &root, int z, const QRectF &rect, const QString &fill)
{
    QDomDocument doc = root.ownerDocument();
    QDomElement item = positioned(doc, QStringLiteral("QGraphicsRectItem"), z, rect.x(), rect.y());
    QDomElement content = doc.createElement(QStringLiteral("content"));
    content.setAttribute(QStringLiteral("rect"), QStringLiteral("0,0,%1,%2").arg(rect.width()).arg(rect.height()));
    content.setAttribute(QStringLiteral("pencolor"), QStringLiteral("0,0,0,0"));
    content.setAttribute(QStringLiteral("penwidth"), 0);
    content.setAttribute(QStringLiteral("brushcolor"), fill);
    item.appendChild(content);
    root.appendChild(item);
}

void addText(QDomElement &root, int z, const QRectF &box, const QString &text, const QFont &font, const QString &color, Qt::Alignment alignment,
             double outline = 0, const QString &outlineColor = QStringLiteral("0,0,0,255"))
{
    QDomDocument doc = root.ownerDocument();
    QDomElement item = positioned(doc, QStringLiteral("QGraphicsTextItem"), z, box.x(), box.y());
    QDomElement content = doc.createElement(QStringLiteral("content"));
    content.setAttribute(QStringLiteral("font"), font.family());
    content.setAttribute(QStringLiteral("font-weight"), int(font.weight()));
    content.setAttribute(QStringLiteral("font-pixel-size"), font.pixelSize());
    content.setAttribute(QStringLiteral("font-italic"), 0);
    content.setAttribute(QStringLiteral("font-underline"), 0);
    content.setAttribute(QStringLiteral("letter-spacing"), 0);
    content.setAttribute(QStringLiteral("box-width"), QString::number(box.width()));
    content.setAttribute(QStringLiteral("box-height"), QString::number(box.height()));
    content.setAttribute(QStringLiteral("alignment"), int(alignment));
    content.setAttribute(QStringLiteral("font-color"), color);
    if (outline > 0) {
        content.setAttribute(QStringLiteral("font-outline"), QString::number(outline));
        content.setAttribute(QStringLiteral("font-outline-color"), outlineColor);
    }
    content.setAttribute(QStringLiteral("shadow"), QStringLiteral("0;#64000000;3;3;3"));
    content.setAttribute(QStringLiteral("typewriter"), QStringLiteral("0;2;0;0;0"));
    content.appendChild(doc.createTextNode(text));
    item.appendChild(content);
    root.appendChild(item);
}

QString opaqueColor(const QColor &color)
{
    return QStringLiteral("%1,%2,%3,255").arg(color.red()).arg(color.green()).arg(color.blue());
}

} // namespace

QString xml(const QString &text, TitleStyle style, QSize frame, int duration, const QString &color)
{
    Look look = lookFor(style);
    if (const QColor custom(color); !color.isEmpty() && custom.isValid()) {
        look.color = opaqueColor(custom);
    }
    const int width = frame.width();
    const int height = frame.height();
    QFont font(QStringLiteral("Segoe UI"));
    font.setPixelSize(std::max(8, int(std::lround(height * look.sizeRatio))));
    font.setWeight(QFont::Bold);
    const double outline = look.outlineRatio > 0 ? std::max(2.0, font.pixelSize() * look.outlineRatio) : 0;

    // Measure like the titler would lay the text out, so the box can be centred
    const QFontMetricsF metrics(font);
    const QStringList lines = text.split(QLatin1Char('\n'));
    double boxWidth = 0;
    for (const QString &line : lines) {
        boxWidth = std::max(boxWidth, metrics.horizontalAdvance(line));
    }
    boxWidth = std::min(std::ceil(boxWidth + 2 * outline), double(width));
    const double boxHeight = std::ceil(metrics.lineSpacing() * lines.size() + 2 * outline);
    const double x = std::max(0.0, (width - boxWidth) / 2);
    double y = 0;
    switch (style) {
    case TitleStyle::CardBlack:
    case TitleStyle::CardDim:
        y = (height - boxHeight) / 2;
        break;
    case TitleStyle::CaptionBottom:
        y = height * 0.90 - boxHeight;
        break;
    case TitleStyle::CaptionTop:
        y = height * 0.08;
        break;
    case TitleStyle::CaptionPop:
        y = height * 0.30 - boxHeight / 2;
        break;
    }

    QDomDocument doc;
    QDomElement root = titleRoot(doc, frame, duration);
    if (look.backgroundAlpha >= 0) {
        addRect(root, 0, {0, 0, double(width), double(height)}, QStringLiteral("0,0,0,%1").arg(look.backgroundAlpha));
    }
    addText(root, 1, {x, y, boxWidth, boxHeight}, text, font, look.color, Qt::AlignHCenter, outline);
    finishTitle(root, frame);
    return doc.toString();
}

QRect povViewport(QSize frame)
{
    // 1.5% on each edge, matching the reference even at preview resolutions.
    const int x = qRound(frame.width() * 0.015);
    const int y = qRound(frame.height() * 0.015);
    return QRect(QPoint(), frame).adjusted(x, y, -x, -y);
}

QString povXml(const QString &pov, const QString &color, QSize frame, int duration, bool placeholder, const QString &reason)
{
    if (frame.isEmpty()) {
        return {};
    }
    const double width = frame.width();
    const double height = frame.height();
    const double scale = std::min(width, height) / 1080.0;
    const QRect viewport = povViewport(frame);
    const double side = viewport.x();
    const double cap = viewport.y();
    const double inset = side + 26 * scale;
    const double outline = 9 * scale;
    const double bearingSpace = 4 * scale;
    const QColor accent(color);
    const QString fill = accent.isValid() ? opaqueColor(accent) : QStringLiteral("79,158,219,255");
    const QString dark = QStringLiteral("16,20,27,255");
    const QString white = QStringLiteral("255,255,255,255");

    QDomDocument doc;
    QDomElement root = titleRoot(doc, frame, duration);
    root.setAttribute(placeholder ? QStringLiteral("contextcut-pov-waiting") : QStringLiteral("contextcut-pov-label"), pov);
    root.setAttribute(QStringLiteral("contextcut-pov-reason"), reason);
    if (placeholder) {
        addRect(root, 0, {0, 0, width, height}, dark);
    }
    addRect(root, 1, {0, 0, width, cap}, fill);
    addRect(root, 1, {0, height - cap, width, cap}, fill);
    addRect(root, 1, {0, 0, side, height}, fill);
    addRect(root, 1, {width - side, 0, side, height}, fill);

    const QString prefix = QStringLiteral("POV ");
    const QString suffix = placeholder ? QStringLiteral(" — chờ source") : QString();
    QString name = pov;
    name.replace(QChar::LineSeparator, QLatin1Char(' ')).replace(QChar::ParagraphSeparator, QLatin1Char(' '));
    QString label = prefix + name + suffix;
    const double available = width - 2 * inset - bearingSpace;
    const int preferredSize = std::max(8, qRound((placeholder ? 76 : 48) * scale));
    const int minimumSize = std::max(8, qRound(45 * scale));
    QFont font(QStringLiteral("Segoe UI"));
    font.setPixelSize(preferredSize);
    font.setWeight(QFont::Bold);
    const double preferredWidth = QFontMetricsF(font).horizontalAdvance(label);
    if (preferredWidth > available) {
        font.setPixelSize(std::max(minimumSize, int(std::floor(preferredSize * available / preferredWidth))));
    }
    const QFontMetricsF metrics(font);
    if (metrics.horizontalAdvance(label) > available) {
        const double nameWidth = std::max(0.0, available - metrics.horizontalAdvance(prefix + suffix));
        label = prefix + metrics.elidedText(name, Qt::ElideRight, nameWidth) + suffix;
        label = metrics.elidedText(label, Qt::ElideRight, available);
    }
    const double boxWidth = std::ceil(metrics.horizontalAdvance(label) + bearingSpace);
    const double boxHeight = std::ceil(metrics.lineSpacing());
    if (placeholder) {
        addText(root, 2, {(width - boxWidth) / 2, (height - boxHeight) / 2, boxWidth, boxHeight}, label, font, white, Qt::AlignHCenter);
    } else {
        // Leave the upper-left HUD visible. A dark keyline also works for pale POV colours.
        const QRectF box(inset, height * 0.235, boxWidth, boxHeight);
        addText(root, 2, box, label, font, white, Qt::AlignLeft, outline + 4 * scale, dark);
        addText(root, 3, box, label, font, white, Qt::AlignLeft, outline, fill);
    }

    finishTitle(root, frame);
    return doc.toString();
}

bool addToBin(const QString &xml, int duration, const QString &name, QString &binId, Fun &undo, Fun &redo)
{
    // Same properties ClipLoadTask sets on a title producer (case ClipType::Text)
    auto producer = std::make_shared<Mlt::Producer>(pCore->getProjectProfile(), nullptr, "kdenlivetitle:");
    if (!producer->is_valid()) {
        return false;
    }
    producer->set("xmldata", xml.toUtf8().constData());
    producer->set("length", duration);
    producer->set("out", duration - 1);
    producer->set("kdenlive:duration", producer->frames_to_time(duration));
    producer->set("kdenlive:clipname", name.toUtf8().constData());
    binId.clear();
    const auto model = pCore->projectItemModel();
    return model->requestAddBinClip(binId, producer, model->getRootFolder()->clipId(), undo, redo);
}

} // namespace ContextCut::TitleClip
