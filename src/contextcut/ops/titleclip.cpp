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
#include <QPointF>
#include <QRectF>
#include <QStringList>
#include <QVector>
#include <algorithm>
#include <utility>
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

QString boxString(const QRectF &box)
{
    return QStringLiteral("%1,%2,%3,%4").arg(box.x()).arg(box.y()).arg(box.width()).arg(box.height());
}

QFont boldFont(int pixelSize)
{
    QFont font(QStringLiteral("Segoe UI"));
    font.setPixelSize(std::max(8, pixelSize));
    font.setWeight(QFont::Bold);
    return font;
}

const QString Accent = QStringLiteral("255,212,0,255");
const QString Ink = QStringLiteral("16,20,27,255");

/** Largest font in [minimum, preferred] whose @p text fits @p available pixels, or -1. */
int fittingSize(const QString &text, int preferred, int minimum, double available)
{
    for (int size = preferred; size >= minimum; --size) {
        if (QFontMetricsF(boldFont(size)).horizontalAdvance(text) <= available) {
            return size;
        }
    }
    return -1;
}

} // namespace

QString dayCounterXml(int day, Corner corner, QSize frame, int duration)
{
    if (frame.isEmpty()) {
        return {};
    }
    const double width = frame.width();
    const double height = frame.height();
    const double scale = std::min(width, height) / 1080.0;
    const double maxWidth = std::floor(width * 0.24);
    const double maxHeight = std::floor(height * 0.14);
    const double padX = std::max(2.0, std::round(16 * scale));
    const double padY = std::max(1.0, std::round(8 * scale));
    const double bar = std::max(2.0, std::round(7 * scale));
    const double bearing = std::max(1.0, std::round(3 * scale));
    const QString label = QStringLiteral("DAY");
    const QString number = QString::number(day);

    int size = std::max(8, qRound(52 * scale));
    double labelWidth = 0;
    double numberWidth = 0;
    double gap = 0;
    double plateWidth = 0;
    double plateHeight = 0;
    for (;; --size) {
        const QFontMetricsF big(boldFont(size));
        const QFontMetricsF small(boldFont(qRound(size * 0.6)));
        labelWidth = std::ceil(small.horizontalAdvance(label) + bearing);
        numberWidth = std::ceil(big.horizontalAdvance(number) + bearing);
        gap = std::ceil(size * 0.22);
        plateWidth = bar + 2 * padX + labelWidth + gap + numberWidth;
        plateHeight = std::ceil(big.lineSpacing() + 2 * padY);
        if ((plateWidth <= maxWidth && plateHeight <= maxHeight) || size <= 8) {
            break;
        }
    }
    plateWidth = std::min(plateWidth, maxWidth);
    plateHeight = std::min(plateHeight, maxHeight);
    const bool left = corner == Corner::TopLeft || corner == Corner::BottomLeft;
    const bool top = corner == Corner::TopLeft || corner == Corner::TopRight;
    const double marginX = std::round(width * 0.03);
    const double marginY = std::round(height * 0.035);
    const QRectF plate(left ? marginX : width - marginX - plateWidth, top ? marginY : height - marginY - plateHeight, plateWidth, plateHeight);

    const QFont big = boldFont(size);
    const QFont small = boldFont(qRound(size * 0.6));
    const QFontMetricsF bigMetrics(big);
    const QFontMetricsF smallMetrics(small);
    const double contentX = left ? plate.x() + bar + padX : plate.x() + padX;
    const double numberY = plate.y() + padY;
    const double numberHeight = std::min(std::ceil(bigMetrics.lineSpacing()), plate.bottom() - numberY);
    // Share the baseline so "DAY" reads as a small caption of the number
    const double labelY = numberY + bigMetrics.ascent() - smallMetrics.ascent();
    const double labelHeight = std::min(std::ceil(smallMetrics.lineSpacing()), plate.bottom() - labelY);
    const double numberX = contentX + labelWidth + gap;
    const double numberBox = std::min(numberWidth, plate.right() - numberX);

    QDomDocument doc;
    QDomElement root = titleRoot(doc, frame, duration);
    root.setAttribute(QStringLiteral("contextcut-day"), day);
    root.setAttribute(QStringLiteral("contextcut-corner"), top ? (left ? QStringLiteral("top_left") : QStringLiteral("top_right"))
                                                              : (left ? QStringLiteral("bottom_left") : QStringLiteral("bottom_right")));
    root.setAttribute(QStringLiteral("contextcut-box"), boxString(plate));
    addRect(root, 0, plate, QStringLiteral("14,16,22,224"));
    addRect(root, 1, {left ? plate.x() : plate.right() - bar, plate.y(), bar, plate.height()}, Accent);
    addText(root, 2, {contentX, labelY, labelWidth, labelHeight}, label, small, Accent, Qt::AlignLeft);
    addText(root, 2, {numberX, numberY, numberBox, numberHeight}, number, big, QStringLiteral("255,255,255,255"), Qt::AlignLeft);
    finishTitle(root, frame);
    return doc.toString();
}

QString calloutXml(CalloutKind kind, const QRectF &normalized, const QString &point, const QString &text, QSize frame, int duration, QString &error)
{
    error.clear();
    if (frame.isEmpty()) {
        error = QStringLiteral("the project has no frame size");
        return {};
    }
    const double width = frame.width();
    const double height = frame.height();
    const double scale = std::min(width, height) / 1080.0;
    // Whole pixels inside the requested rectangle, never outside it
    const QRectF area(QPointF(std::ceil(normalized.left() * width), std::ceil(normalized.top() * height)),
                      QPointF(std::floor(normalized.right() * width), std::floor(normalized.bottom() * height)));
    const double minSide = std::max(24.0, std::round(64 * scale));
    if (area.width() < minSide || area.height() < minSide) {
        error = QStringLiteral("rect is %1x%2 px; a callout needs at least %3 px on each side (%4 x %5 normalized)")
                    .arg(std::max(0.0, area.width()))
                    .arg(std::max(0.0, area.height()))
                    .arg(minSide)
                    .arg(minSide / width, 0, 'f', 3)
                    .arg(minSide / height, 0, 'f', 3);
        return {};
    }
    const double stroke = std::max(3.0, std::round(7 * scale));
    const double key = std::max(1.0, std::round(2 * scale));
    const double edge = stroke + 2 * key;
    const double bearing = std::max(1.0, std::round(3 * scale));
    const double padX = std::max(2.0, std::round(12 * scale));
    const double padY = std::max(1.0, std::round(5 * scale));
    const QString label = text.simplified();

    // Label pill: measured first so an overflow is reported before anything is drawn
    QFont font;
    double pillWidth = 0;
    double pillHeight = 0;
    double textWidth = 0;
    if (!label.isEmpty()) {
        const double available = (kind == CalloutKind::Frame ? area.width() - 2 * edge : area.width()) - 2 * padX - bearing;
        const int preferred = std::max(10, qRound(34 * scale));
        const int minimum = std::max(9, qRound(26 * scale));
        const int size = fittingSize(label, preferred, minimum, available);
        if (size < 0) {
            const double needed = std::ceil(QFontMetricsF(boldFont(minimum)).horizontalAdvance(label) + 2 * padX + bearing +
                                            (kind == CalloutKind::Frame ? 2 * edge : 0));
            error = QStringLiteral("text \"%1\" needs %2 px but rect is %3 px wide: shorten text or widen rect").arg(label).arg(needed).arg(area.width());
            return {};
        }
        font = boldFont(size);
        const QFontMetricsF metrics(font);
        textWidth = std::ceil(metrics.horizontalAdvance(label) + bearing);
        pillWidth = textWidth + 2 * padX;
        pillHeight = std::ceil(metrics.lineSpacing() + 2 * padY);
    }

    QDomDocument doc;
    QDomElement root = titleRoot(doc, frame, duration);
    root.setAttribute(QStringLiteral("contextcut-callout"), kind == CalloutKind::Frame ? QStringLiteral("frame") : QStringLiteral("arrow"));
    root.setAttribute(QStringLiteral("contextcut-box"), boxString(area));
    const QString keyline = QStringLiteral("16,20,27,200");
    const double l = area.left();
    const double t = area.top();
    const double w = area.width();
    const double h = area.height();

    if (kind == CalloutKind::Frame) {
        if (pillHeight > 0 && pillHeight > (h - 2 * edge) * 0.5) {
            error = QStringLiteral("rect is %1 px tall; the label needs at least %2 px: make rect taller or drop text").arg(h).arg(std::ceil(2 * pillHeight + 2 * edge));
            return {};
        }
        // Dark keyline under a bright stroke, both as strips so nothing reaches outside the rectangle
        addRect(root, 0, {l, t, w, edge}, keyline);
        addRect(root, 0, {l, t + h - edge, w, edge}, keyline);
        addRect(root, 0, {l, t + edge, edge, h - 2 * edge}, keyline);
        addRect(root, 0, {l + w - edge, t + edge, edge, h - 2 * edge}, keyline);
        addRect(root, 1, {l + key, t + key, w - 2 * key, stroke}, Accent);
        addRect(root, 1, {l + key, t + h - key - stroke, w - 2 * key, stroke}, Accent);
        addRect(root, 1, {l + key, t + key + stroke, stroke, h - 2 * key - 2 * stroke}, Accent);
        addRect(root, 1, {l + w - key - stroke, t + key + stroke, stroke, h - 2 * key - 2 * stroke}, Accent);
        if (pillHeight > 0) {
            const QRectF pill(l + edge, t + edge, pillWidth, pillHeight);
            addRect(root, 2, pill, Accent);
            addText(root, 3, {pill.x() + padX, pill.y() + padY, textWidth, pillHeight - 2 * padY}, label, font, Ink, Qt::AlignLeft);
        }
        finishTitle(root, frame);
        return doc.toString();
    }

    const int dx = point.contains(QLatin1String("right")) ? 1 : point.contains(QLatin1String("left")) ? -1 : 0;
    const int dy = point.contains(QLatin1String("down")) ? 1 : point.contains(QLatin1String("up")) ? -1 : 0;
    QRectF arrowArea = area;
    if (pillHeight > 0) {
        // Label on the tail side so it never covers the target
        const double gap = std::max(2.0, std::round(8 * scale));
        const bool labelAtBottom = dy < 0;
        const QRectF pill(l + (w - pillWidth) / 2, labelAtBottom ? t + h - pillHeight : t, pillWidth, pillHeight);
        arrowArea = labelAtBottom ? QRectF(l, t, w, h - pillHeight - gap) : QRectF(l, t + pillHeight + gap, w, h - pillHeight - gap);
        if (arrowArea.height() < minSide * 0.75) {
            error = QStringLiteral("rect is %1 px tall; an arrow with this label needs at least %2 px: make rect taller or drop text")
                        .arg(h)
                        .arg(std::ceil(pillHeight + gap + minSide * 0.75));
            return {};
        }
        addRect(root, 2, pill, Accent);
        addText(root, 3, {pill.x() + padX, pill.y() + padY, textWidth, pillHeight - 2 * padY}, label, font, Ink, Qt::AlignLeft);
    }

    const double inset = 2 * key;
    const QRectF inner = arrowArea.adjusted(inset, inset, -inset, -inset);
    const QPointF centre = inner.center();
    // Diagonals stay at 45 degrees even in a very wide or tall callout.
    const double diagonal = std::min(inner.width(), inner.height());
    const QPointF half(dx * (dy ? diagonal : inner.width()) / 2, dy * (dx ? diagonal : inner.height()) / 2);
    const QPointF tip = centre + half;
    const QPointF tail = centre - half;
    const QPointF along = tip - tail;
    const double length = std::hypot(along.x(), along.y());
    const QPointF u = along / length;
    const QPointF n(-u.y(), u.x());
    const double thickness = std::min(inner.width(), inner.height());
    const double headHalf = std::min(0.24 * length, 0.5 * thickness);
    const double headLength = std::min(headHalf * 1.25, 0.6 * length);
    const double shaftHalf = headHalf * 0.42;
    const QPointF base = tip - headLength * u;
    QVector<QPointF> points{tail + shaftHalf * n, base + shaftHalf * n, base + headHalf * n, tip, base - headHalf * n, base - shaftHalf * n, tail - shaftHalf * n};
    // Shrink towards the tip until every corner lies inside the rectangle
    double fit = 1;
    for (const QPointF &p : std::as_const(points)) {
        const QPointF d = p - tip;
        if (d.x() > 1e-9) {
            fit = std::min(fit, (inner.right() - tip.x()) / d.x());
        } else if (d.x() < -1e-9) {
            fit = std::min(fit, (inner.left() - tip.x()) / d.x());
        }
        if (d.y() > 1e-9) {
            fit = std::min(fit, (inner.bottom() - tip.y()) / d.y());
        } else if (d.y() < -1e-9) {
            fit = std::min(fit, (inner.top() - tip.y()) / d.y());
        }
    }
    QStringList coords;
    for (QPointF &p : points) {
        p = tip + std::max(0.0, fit) * (p - tip) - arrowArea.topLeft();
        coords << QStringLiteral("%1,%2").arg(p.x(), 0, 'f', 2).arg(p.y(), 0, 'f', 2);
    }
    const QString svg = QStringLiteral("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"%1\" height=\"%2\" viewBox=\"0 0 %1 %2\">"
                                       "<polygon points=\"%3\" fill=\"#FFD400\" stroke=\"#10141B\" stroke-opacity=\"0.85\" stroke-width=\"%4\" "
                                       "stroke-linejoin=\"round\"/></svg>")
                            .arg(arrowArea.width())
                            .arg(arrowArea.height())
                            .arg(coords.join(QLatin1Char(' ')))
                            .arg(2 * key);
    QDomElement item = positioned(doc, QStringLiteral("QGraphicsSvgItem"), 1, arrowArea.x(), arrowArea.y());
    QDomElement content = doc.createElement(QStringLiteral("content"));
    content.setAttribute(QStringLiteral("base64"), QString::fromLatin1(svg.toUtf8().toBase64()));
    item.appendChild(content);
    root.appendChild(item);
    finishTitle(root, frame);
    return doc.toString();
}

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
