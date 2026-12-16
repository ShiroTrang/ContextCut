/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "timelineops.h"
#include "bin/model/markerlistmodel.hpp"
#include "bin/model/subtitlemodel.hpp"
#include "core.h"
#include "mainwindow.h"
#include "effects/effectstack/model/effectstackmodel.hpp"
#include "kdenlivesettings.h"
#include "timelineaccess.h"
#include "timeline2/model/timelinefunctions.hpp"
#include "titleclip.h"

#include <QDomDocument>
#include <QHash>
#include <QJsonArray>
#include <QLocale>
#include <QPoint>
#include <QPointF>
#include <QRectF>
#include <QSize>
#include <QVector>
#include <climits>
#include <mlt++/MltProperties.h>

namespace ContextCut::TimelineOps {

namespace {

constexpr int TitleNameLength = 40;

bool fail(OpOutcome &outcome, const QString &field, const QString &error)
{
    outcome.field = field;
    outcome.error = error;
    return false;
}

/** Subtitle edits pass updateFilter=false (rewriting the subtitle file per line is slow); this rewrites it once. Call with
    @p last false before the edits (it then runs last on undo) and with @p last true after them (runs last on redo, and now). */
void refreshSubtitles(const std::shared_ptr<SubtitleModel> &subs, bool last, Fun &undo, Fun &redo)
{
    Fun refresh = [weak = std::weak_ptr<SubtitleModel>(subs)]() {
        if (auto model = weak.lock()) {
            Q_EMIT model->modelChanged();
        }
        return true;
    };
    Fun noop = []() { return true; };
    if (last) {
        refresh();
        UPDATE_UNDO_REDO_NOLOCK(refresh, noop, undo, redo);
    } else {
        UPDATE_UNDO_REDO_NOLOCK(noop, refresh, undo, redo);
    }
}

/** Removes one subtitle with undo (TimelineModel::requestSubtitleDeletion is protected; same lambdas). */
bool removeSubtitle(const std::shared_ptr<SubtitleModel> &subs, int id, Fun &undo, Fun &redo)
{
    const GenTime start = subs->getSubtitlePosition(id);
    const int layer = subs->getLayerForId(id);
    const SubtitleEvent event = subs->getSubtitle(layer, start);
    Fun operation = [subs, id]() { return subs->removeSubtitle(id, false, false); };
    Fun reverse = [subs, id, layer, start, event]() { return subs->addSubtitle(id, {layer, start}, event, false, false); };
    if (!operation()) {
        return false;
    }
    UPDATE_UNDO_REDO_NOLOCK(operation, reverse, undo, redo);
    return true;
}

/** cut_range on the subtitle track: subtitles inside [start, end) go, those crossing it shrink, later ones move back. */
bool shiftSubtitles(const std::shared_ptr<TimelineItemModel> &timeline, int start, int end, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    if (!timeline->hasSubtitleModel() || timeline->getSubtitleModel()->count() == 0 || timeline->getSubtitleModel()->isLocked()) {
        return true;
    }
    const auto subs = timeline->getSubtitleModel();
    const int length = end - start;
    const QList<SubtitleSpan> all = OpValidator::subtitlesIn(timeline, -1, 0, INT_MAX);
    refreshSubtitles(subs, false, undo, redo);
    // Deletions and shrinks first, so moved subtitles never land on a start position still in use
    for (const SubtitleSpan &s : all) {
        bool ok = true;
        if (s.start >= start && s.end <= end) {
            ok = step(undo, redo, [&](Fun &u, Fun &r) { return removeSubtitle(subs, s.id, u, r); });
        } else if (s.start < start && s.end > start) {
            const int newEnd = s.end >= end ? s.end - length : start;
            ok = step(undo, redo, [&](Fun &u, Fun &r) { return subs->requestResize(s.id, newEnd - s.start, true, u, r, false); });
        }
        if (!ok) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not cut subtitle %1").arg(s.id));
        }
    }
    for (const SubtitleSpan &s : all) {
        bool ok = true;
        if (s.start >= start && s.start < end && s.end > end) {
            ok = step(undo, redo, [&](Fun &u, Fun &r) {
                return timeline->requestSubtitleMove(s.id, s.layer, start, true, false, false, false, u, r) &&
                       subs->requestResize(s.id, s.end - end, true, u, r, false);
            });
        } else if (s.start >= end) {
            ok = step(undo, redo, [&](Fun &u, Fun &r) { return timeline->requestSubtitleMove(s.id, s.layer, s.start - length, true, false, false, false, u, r); });
        }
        if (!ok) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not move subtitle %1").arg(s.id));
        }
    }
    refreshSubtitles(subs, true, undo, redo);
    return true;
}

QList<int> trackIdsTopDown(const std::shared_ptr<TimelineItemModel> &timeline)
{
    const auto ids = timeline->getAllTracksIds();
    QList<int> ordered(ids.begin(), ids.end());
    std::sort(ordered.begin(), ordered.end(), [&timeline](int a, int b) { return timeline->getTrackPosition(a) > timeline->getTrackPosition(b); });
    return ordered;
}

/** A timeline clip of bin clip @p binId frames [in, out) on @p trackId at @p position (requestClipInsertion without its dialogs). */
bool placeClip(const std::shared_ptr<TimelineItemModel> &timeline, const QString &binId, int in, int out, PlaylistState::ClipState state, int audioStream,
               int trackId, int position, Fun &undo, Fun &redo, int &clipId)
{
    const QString zone = QStringLiteral("%1/%2/%3").arg(binId).arg(in).arg(out - 1); // out is inclusive in Kdenlive's "id/in/out"
    return step(undo, redo, [&](Fun &u, Fun &r) { return TimelineAccess::createClip(*timeline, zone, clipId, state, audioStream, u, r); }) &&
           step(undo, redo, [&](Fun &u, Fun &r) {
               return timeline->requestClipMove(clipId, trackId, position, true, true, true, true, u, r) == TimelineModel::MoveSuccess;
           });
}

bool cutRange(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const int start = op.frame(QStringLiteral("start_f"));
    const int end = op.frame(QStringLiteral("end_f"));
    const QPoint zone(start, end);
    QVector<int> tracks;
    for (int tid : timeline->getAllTracksIds()) {
        if (!timeline->trackIsLocked(tid)) {
            tracks << tid;
        }
    }
    // Same sequence as TimelineFunctions::extractZoneWithUndo, but on every unlocked track instead of the active (target) ones
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::breakAffectedGroups(timeline, tracks, zone, u, r); })) {
        return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not ungroup the clips crossing the range"));
    }
    for (int tid : std::as_const(tracks)) {
        if (!step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::liftZone(timeline, tid, zone, u, r); })) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not cut track %1").arg(timeline->getTrackTagById(tid)));
        }
    }
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::removeSpace(timeline, zone, u, r, tracks, false); })) {
        return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not close the gap"));
    }
    // Guides follow the cut like Extract Zone does when every track is affected
    const auto guides = timeline->getGuideModel();
    if (guides && tracks.size() == int(timeline->getAllTracksIds().size()) && !KdenliveSettings::lockedGuides()) {
        const double fps = pCore->getCurrentFps();
        for (const CommentedTime &guide : guides->getMarkersInRange(start, end - 1)) {
            if (!step(undo, redo, [&](Fun &u, Fun &r) { return guides->removeMarker(guide.time(), u, r); })) {
                return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not remove a guide inside the range"));
            }
        }
        const QList<CommentedTime> later = guides->getMarkersInRange(end, -1);
        if (!later.isEmpty() &&
            !step(undo, redo, [&](Fun &u, Fun &r) { return guides->moveMarkers(later, GenTime(end, fps), GenTime(start, fps), u, r); })) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not move the guides after the range"));
        }
    }
    return shiftSubtitles(timeline, start, end, undo, redo, outcome);
}

bool split(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const int cid = op.frame(QStringLiteral("clip_id"));
    const int at = op.frame(QStringLiteral("at_f"));
    const std::unordered_set<int> before = OpValidator::groupOf(timeline, cid);
    QList<int> cutTracks;
    for (int tid : trackIdsTopDown(timeline)) {
        for (int id : before) {
            const int start = timeline->getClipPosition(id);
            if (timeline->getClipTrackId(id) == tid && start < at && at < start + timeline->getClipPlaytime(id) && !cutTracks.contains(tid)) {
                cutTracks << tid;
            }
        }
    }
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::requestClipCut(timeline, cid, at, u, r); })) {
        return fail(outcome, QStringLiteral("at_f"), QStringLiteral("Kdenlive refused to cut clip %1 at %2").arg(cid).arg(at));
    }
    for (int tid : std::as_const(cutTracks)) {
        const int right = timeline->getClipByPosition(tid, at);
        if (right >= 0 && before.count(right) == 0) {
            outcome.created << right;
        }
    }
    return true;
}

bool trim(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const int cid = op.frame(QStringLiteral("clip_id"));
    const int start = timeline->getClipPosition(cid);
    const int end = start + timeline->getClipPlaytime(cid);
    const int newStart = op.has(QStringLiteral("start_f")) ? op.frame(QStringLiteral("start_f")) : start;
    const int newEnd = op.has(QStringLiteral("end_f")) ? op.frame(QStringLiteral("end_f")) : end;
    const std::unordered_set<int> group = OpValidator::groupOf(timeline, cid);
    // Like TimelineModel::requestItemResize: grouped clips sharing the moved edge follow it. Right edge first, then left.
    for (const bool right : {true, false}) {
        const int edge = right ? end : start;
        const int target = right ? newEnd : newStart;
        if (edge == target) {
            continue;
        }
        for (int id : group) {
            const int position = timeline->getClipPosition(id);
            const int itemEnd = position + timeline->getClipPlaytime(id);
            if ((right ? itemEnd : position) != edge) {
                continue;
            }
            int size = right ? target - position : itemEnd - target;
            if (!step(undo, redo, [&](Fun &u, Fun &r) { return timeline->requestItemResize(id, size, right, true, u, r); })) {
                return fail(outcome, right ? QStringLiteral("end_f") : QStringLiteral("start_f"),
                            QStringLiteral("Kdenlive refused to resize clip %1 to [%2, %3)").arg(id).arg(newStart).arg(newEnd));
            }
        }
    }
    if (timeline->getClipPosition(cid) != newStart || timeline->getClipPosition(cid) + timeline->getClipPlaytime(cid) != newEnd) {
        return fail(outcome, QStringLiteral("end_f"), QStringLiteral("Kdenlive resized clip %1 to a different range").arg(cid));
    }
    return true;
}

bool move(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const int cid = op.frame(QStringLiteral("clip_id"));
    const int at = op.frame(QStringLiteral("at_f"));
    const int currentTrack = timeline->getClipTrackId(cid);
    const int root = OpValidator::groupRoot(timeline, cid);
    bool moved = false;
    if (root >= 0) {
        const int deltaTrack = timeline->getTrackPosition(op.track) - timeline->getTrackPosition(currentTrack);
        const int deltaPos = at - timeline->getClipPosition(cid);
        moved = step(undo, redo, [&](Fun &u, Fun &r) { return timeline->requestGroupMove(cid, root, deltaTrack, deltaPos, true, true, u, r); });
    } else {
        moved = step(undo, redo,
                     [&](Fun &u, Fun &r) { return timeline->requestClipMove(cid, op.track, at, true, true, true, true, u, r) == TimelineModel::MoveSuccess; });
    }
    if (!moved) {
        return fail(outcome, QStringLiteral("at_f"), QStringLiteral("Kdenlive refused to move clip %1 to %2").arg(cid).arg(at));
    }
    if (timeline->getClipPosition(cid) != at || timeline->getClipTrackId(cid) != op.track) {
        return fail(outcome, QStringLiteral("at_f"), QStringLiteral("Kdenlive placed clip %1 somewhere else").arg(cid));
    }
    return true;
}

bool applyVolume(const std::shared_ptr<TimelineItemModel> &timeline, int clip, double gain, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    if (gain == 0) {
        return true;
    }
    // Hiệu ứng Volume (data/effects/volume.xml) dùng chuỗi animation MLT cho level, với một keyframe ở đầu clip.
    QDomDocument doc;
    QDomElement effects = doc.createElement(QStringLiteral("effects"));
    effects.setAttribute(QStringLiteral("parentIn"), timeline->getClipIn(clip));
    QDomElement effect = doc.createElement(QStringLiteral("effect"));
    effect.setAttribute(QStringLiteral("id"), QStringLiteral("volume"));
    QDomElement level = doc.createElement(QStringLiteral("property"));
    level.setAttribute(QStringLiteral("name"), QStringLiteral("level"));
    level.appendChild(doc.createTextNode(QStringLiteral("0=%1").arg(gain)));
    effect.appendChild(level);
    effects.appendChild(effect);
    doc.appendChild(effects);
    const auto stack = timeline->getClipEffectStackModel(clip);
    if (!stack || !step(undo, redo, [&](Fun &u, Fun &r) { return stack->copyXmlEffectWithUndo(effects, u, r); })) {
        return fail(outcome, QStringLiteral("gain_db"), QStringLiteral("Kdenlive không thêm được hiệu ứng Volume"));
    }
    return true;
}

bool insertClip(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const QString binId = op.string(QStringLiteral("source"));
    const int in = op.frame(QStringLiteral("in_f"));
    const int at = op.frame(QStringLiteral("at_f"));
    const bool audioOnly = timeline->isAudioTrack(op.track);
    int main = -1;
    if (!placeClip(timeline, binId, in, op.outF, audioOnly ? PlaylistState::AudioOnly : PlaylistState::VideoOnly, audioOnly ? op.audioStream : -1, op.track,
                   at, undo, redo, main)) {
        return fail(outcome, QStringLiteral("at_f"), QStringLiteral("Kdenlive could not place \"%1\" on %2").arg(binId, timeline->getTrackTagById(op.track)));
    }
    outcome.created << main;
    const double gain = op.number(QStringLiteral("gain_db"));
    if (audioOnly) {
        return applyVolume(timeline, main, gain, undo, redo, outcome);
    }
    if (op.audioTrack < 0) {
        if (gain != 0) {
            outcome.warnings << OpIssue{op.index, QStringLiteral("gain_db"), QStringLiteral("Bỏ qua gain_db vì không có clip tiếng")};
        }
        return true;
    }
    int audio = -1;
    if (!placeClip(timeline, binId, in, op.outF, PlaylistState::AudioOnly, op.audioStream, op.audioTrack, at, undo, redo, audio)) {
        return fail(outcome, QStringLiteral("audio_track"),
                    QStringLiteral("Kdenlive could not place the audio of \"%1\" on %2").arg(binId, timeline->getTrackTagById(op.audioTrack)));
    }
    outcome.created << audio;
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return timeline->requestClipsGroup({main, audio}, u, r, GroupType::AVSplit) >= 0; })) {
        return fail(outcome, QStringLiteral("audio_track"), QStringLiteral("Kdenlive could not link the picture and audio clips"));
    }
    return applyVolume(timeline, audio, gain, undo, redo, outcome);
}

bool addMusic(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const QString binId = op.string(QStringLiteral("source"));
    int clip = -1;
    if (!placeClip(timeline, binId, op.frame(QStringLiteral("in_f")), op.outF, PlaylistState::AudioOnly, op.audioStream, op.track,
                   op.frame(QStringLiteral("at_f")), undo, redo, clip)) {
        return fail(outcome, QStringLiteral("at_f"), QStringLiteral("Kdenlive could not place \"%1\" on %2").arg(binId, timeline->getTrackTagById(op.track)));
    }
    outcome.created << clip;
    return applyVolume(timeline, clip, op.number(QStringLiteral("gain_db")), undo, redo, outcome);
}

bool addText(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, TitleStyle style, const QString &text, Fun &undo, Fun &redo,
             OpOutcome &outcome, const QString &color = QString())
{
    const int start = op.frame(QStringLiteral("start_f"));
    const int duration = op.frame(QStringLiteral("end_f")) - start;
    QString name = QString(text).replace(QLatin1Char('\n'), QLatin1Char(' ')).simplified();
    if (name.size() > TitleNameLength) {
        name = name.left(TitleNameLength - 1) + QStringLiteral("…");
    }
    QString binId;
    const QString xml = TitleClip::xml(text, style, pCore->getCurrentFrameSize(), duration, color);
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TitleClip::addToBin(xml, duration, name, binId, u, r); })) {
        return fail(outcome, QStringLiteral("text"), QStringLiteral("Kdenlive could not create the title clip"));
    }
    int clip = -1;
    if (!placeClip(timeline, binId, 0, duration, PlaylistState::VideoOnly, -1, op.track, start, undo, redo, clip)) {
        return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not place the title on %1").arg(timeline->getTrackTagById(op.track)));
    }
    outcome.created << clip;
    return true;
}

bool titleCard(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const TitleStyle style = op.string(QStringLiteral("style")) == QLatin1String("dim") ? TitleStyle::CardDim : TitleStyle::CardBlack;
    return addText(timeline, op, style, op.string(QStringLiteral("text")), undo, redo, outcome);
}

bool caption(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const QString styleName = op.string(QStringLiteral("style"));
    const TitleStyle style = styleName == QLatin1String("top")   ? TitleStyle::CaptionTop
                             : styleName == QLatin1String("pop") ? TitleStyle::CaptionPop
                                                                 : TitleStyle::CaptionBottom;
    const QString speaker = op.string(QStringLiteral("speaker")).trimmed();
    QString text = op.string(QStringLiteral("text"));
    if (!speaker.isEmpty() && op.flag(QStringLiteral("label"))) {
        text = QStringLiteral("%1: %2").arg(speaker, text);
    }
    if (op.flag(QStringLiteral("uppercase"))) {
        text = QLocale(QLocale::Vietnamese).toUpper(text);
    }
    return addText(timeline, op, style, text, undo, redo, outcome, op.string(QStringLiteral("color")));
}

/** A prepared title document as a new bin clip placed over [start_f, end_f) on op.track. */
bool placeTitle(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, const QString &xml, const QString &name, const QString &field, Fun &undo,
                Fun &redo, OpOutcome &outcome)
{
    const int start = op.frame(QStringLiteral("start_f"));
    const int duration = op.frame(QStringLiteral("end_f")) - start;
    QString binId;
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TitleClip::addToBin(xml, duration, name, binId, u, r); })) {
        return fail(outcome, field, QStringLiteral("Kdenlive could not create the title clip"));
    }
    int clip = -1;
    if (!placeClip(timeline, binId, 0, duration, PlaylistState::VideoOnly, -1, op.track, start, undo, redo, clip)) {
        return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not place the title on %1").arg(timeline->getTrackTagById(op.track)));
    }
    outcome.created << clip;
    return true;
}

bool dayCounter(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const QString styleName = op.string(QStringLiteral("style"));
    const TitleClip::Corner corner = styleName == QLatin1String("top_right")      ? TitleClip::Corner::TopRight
                                     : styleName == QLatin1String("bottom_left")  ? TitleClip::Corner::BottomLeft
                                     : styleName == QLatin1String("bottom_right") ? TitleClip::Corner::BottomRight
                                                                                  : TitleClip::Corner::TopLeft;
    const int day = op.frame(QStringLiteral("day"));
    const int duration = op.frame(QStringLiteral("end_f")) - op.frame(QStringLiteral("start_f"));
    const QString xml = TitleClip::dayCounterXml(day, corner, pCore->getCurrentFrameSize(), duration);
    if (xml.isEmpty()) {
        return fail(outcome, QStringLiteral("day"), QStringLiteral("the project has no frame size"));
    }
    return placeTitle(timeline, op, xml, QStringLiteral("DAY %1").arg(day), QStringLiteral("day"), undo, redo, outcome);
}

bool callout(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const bool arrow = op.string(QStringLiteral("kind")) == QLatin1String("arrow");
    const QJsonArray values = op.params.value(QLatin1String("rect")).toArray();
    const QRectF rect(values.at(0).toDouble(), values.at(1).toDouble(), values.at(2).toDouble(), values.at(3).toDouble());
    const QString text = op.string(QStringLiteral("text"));
    const int duration = op.frame(QStringLiteral("end_f")) - op.frame(QStringLiteral("start_f"));
    QString message;
    const QString xml = TitleClip::calloutXml(arrow ? TitleClip::CalloutKind::Arrow : TitleClip::CalloutKind::Frame, rect, op.string(QStringLiteral("point")),
                                              text, pCore->getCurrentFrameSize(), duration, message);
    if (xml.isEmpty()) {
        return fail(outcome, message.startsWith(QLatin1String("text")) ? QStringLiteral("text") : QStringLiteral("rect"), message);
    }
    QString name = arrow ? QStringLiteral("Mũi tên") : QStringLiteral("Khung");
    if (!text.simplified().isEmpty()) {
        name += QStringLiteral(": ") + text.simplified();
    }
    if (name.size() > TitleNameLength) {
        name = name.left(TitleNameLength - 1) + QStringLiteral("…");
    }
    return placeTitle(timeline, op, xml, name, QStringLiteral("rect"), undo, redo, outcome);
}

bool addTransform(const std::shared_ptr<TimelineItemModel> &timeline, int cid, Mlt::Properties &keys, Fun &undo, Fun &redo)
{
    // Kdenlive's Transform effect (data/effects/qtblend.xml), added the way pasted effects are (like add_music's Volume)
    QDomDocument doc;
    QDomElement effects = doc.createElement(QStringLiteral("effects"));
    effects.setAttribute(QStringLiteral("parentIn"), timeline->getClipIn(cid));
    QDomElement effect = doc.createElement(QStringLiteral("effect"));
    effect.setAttribute(QStringLiteral("id"), QStringLiteral("qtblend"));
    QDomElement rect = doc.createElement(QStringLiteral("property"));
    rect.setAttribute(QStringLiteral("name"), QStringLiteral("rect"));
    rect.appendChild(doc.createTextNode(QString::fromUtf8(keys.get("rect"))));
    effect.appendChild(rect);
    effects.appendChild(effect);
    doc.appendChild(effects);
    const auto stack = timeline->getClipEffectStackModel(cid);
    return stack && step(undo, redo, [&](Fun &u, Fun &r) { return stack->copyXmlEffectWithUndo(effects, u, r); });
}

bool addPov(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const bool waiting = op.type == QLatin1String("pov_placeholder");
    const int start = op.frame(QStringLiteral("start_f"));
    const int duration = op.frame(QStringLiteral("end_f")) - start;
    if (op.placeholder >= 0 && !step(undo, redo, [&](Fun &u, Fun &r) {
            // requestItemDeletion deletes an entire group, including a temporary selection group.
            return !TimelineAccess::groups(*timeline).isInGroup(op.placeholder) && timeline->requestItemDeletion(op.placeholder, u, r, true);
        })) {
        return fail(outcome, QStringLiteral("track"), QStringLiteral("Kdenlive could not remove the waiting POV title"));
    }
    if (!waiting) {
        int video = -1;
        if (!placeClip(timeline, op.string(QStringLiteral("source")), op.frame(QStringLiteral("in_f")), op.outF, PlaylistState::VideoOnly, -1,
                       op.track, start, undo, redo, video)) {
            return fail(outcome, QStringLiteral("track"), QStringLiteral("Kdenlive could not place the synced POV video"));
        }
        // Fit the whole friend's recording inside the border, including the HUD at the edges.
        const QRect view = TitleClip::povViewport(pCore->getCurrentFrameSize());
        const mlt_rect fit{double(view.x()), double(view.y()), double(view.width()), double(view.height()), 1.0};
        Mlt::Properties keys;
        keys.anim_set("rect", fit, timeline->getClipIn(video), 0, mlt_keyframe_linear);
        if (!addTransform(timeline, video, keys, undo, redo)) {
            return fail(outcome, QStringLiteral("track"), QStringLiteral("Kdenlive could not fit the POV video inside its border"));
        }
        outcome.created << video;
    }

    const QString pov = op.string(QStringLiteral("pov"));
    const QString name = (waiting ? QStringLiteral("POV %1 — chờ source") : QStringLiteral("POV %1")).arg(pov);
    QString xml = TitleClip::povXml(pov, op.string(QStringLiteral("color")), pCore->getCurrentFrameSize(), duration, waiting,
                                   op.string(QStringLiteral("reason")));
    const QString trackField = waiting ? QStringLiteral("track") : QStringLiteral("label_track");
    if (xml.isEmpty()) {
        return fail(outcome, trackField, QStringLiteral("Kdenlive could not prepare the POV title"));
    }
    if (waiting) {
        QDomDocument doc;
        if (!doc.setContent(xml)) {
            return fail(outcome, trackField, QStringLiteral("Kdenlive could not prepare the waiting title"));
        }
        QDomElement root = doc.documentElement();
        root.setAttribute(QStringLiteral("contextcut-pov-start"), start);
        root.setAttribute(QStringLiteral("contextcut-pov-track"), timeline->getTrackTagById(op.track));
        xml = doc.toString();
    }
    QString binId;
    if (!step(undo, redo, [&](Fun &u, Fun &r) { return TitleClip::addToBin(xml, duration, name, binId, u, r); })) {
        return fail(outcome, trackField, QStringLiteral("Kdenlive could not create the POV title"));
    }
    const int titleTrack = waiting ? op.track : op.labelTrack;
    int title = -1;
    if (!placeClip(timeline, binId, 0, duration, PlaylistState::VideoOnly, -1, titleTrack, start, undo, redo, title)) {
        return fail(outcome, trackField, QStringLiteral("Kdenlive could not place the POV title on %1").arg(timeline->getTrackTagById(titleTrack)));
    }
    outcome.created << title;
    return true;
}

bool addSubtitles(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    if (!timeline->hasSubtitleModel()) {
        // Creating the subtitle track is not an undo step in Kdenlive either (MainWindow::slotAddSubtitle)
        pCore->window()->showSubtitleTrack();
    }
    const auto subs = timeline->getSubtitleModel();
    if (!subs) {
        return fail(outcome, QStringLiteral("items"), QStringLiteral("Kdenlive could not create the subtitle track"));
    }
    const double fps = pCore->getCurrentFps();
    const int layer = op.frame(QStringLiteral("layer"));
    const QJsonArray items = op.params.value(QLatin1String("items")).toArray();
    refreshSubtitles(subs, false, undo, redo);
    for (int i = 0; i < items.size(); ++i) {
        const QJsonObject item = items.at(i).toObject();
        const GenTime start(item.value(QLatin1String("start_f")).toInt(), fps);
        const SubtitleEvent event(true, GenTime(item.value(QLatin1String("end_f")).toInt(), fps), QStringLiteral("Default"),
                                  item.value(QLatin1String("speaker")).toString(), 0, 0, 0, QString(), item.value(QLatin1String("text")).toString());
        // SubtitleModel::addSubtitle(…, undo, redo) reports success even when the model refuses the line: check first and after
        const bool free = subs->getIdForStartPos(layer, start) < 0;
        if (free) {
            step(undo, redo, [&](Fun &u, Fun &r) { return subs->addSubtitle({layer, start}, event, u, r, false); });
        }
        const int id = free ? subs->getIdForStartPos(layer, start) : -1;
        if (id < 0) {
            return fail(outcome, QStringLiteral("items"), QStringLiteral("Kdenlive refused items[%1] (a subtitle already starts at frame %2 on layer %3)")
                                                                .arg(i)
                                                                .arg(item.value(QLatin1String("start_f")).toInt())
                                                                .arg(layer));
        }
        outcome.created << id;
    }
    refreshSubtitles(subs, true, undo, redo);
    return true;
}

bool clearSubtitles(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    if (!timeline->hasSubtitleModel()) {
        return true;
    }
    const auto subs = timeline->getSubtitleModel();
    const int start = op.frame(QStringLiteral("start_f"));
    const int end = op.frame(QStringLiteral("end_f"));
    const int layer = op.has(QStringLiteral("layer")) ? op.frame(QStringLiteral("layer")) : -1;
    refreshSubtitles(subs, false, undo, redo);
    for (const SubtitleSpan &s : OpValidator::subtitlesIn(timeline, layer, start, INT_MAX)) {
        if (s.start >= end) {
            break;
        }
        if (s.start >= start && !step(undo, redo, [&](Fun &u, Fun &r) { return removeSubtitle(subs, s.id, u, r); })) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive could not remove subtitle %1").arg(s.id));
        }
    }
    refreshSubtitles(subs, true, undo, redo);
    return true;
}

/** Transform rectangle (profile pixels) for zoom @p s that keeps the frame point (fx, fy) where it is. */
mlt_rect zoomRect(double s, double fx, double fy, const QSize &frame)
{
    return {double(qRound(fx * frame.width() * (1 - s))), double(qRound(fy * frame.height() * (1 - s))), double(qRound(frame.width() * s)),
            double(qRound(frame.height() * s)), 1.0};
}

mlt_keyframe_type easeType(const QString &ease)
{
    if (ease == QLatin1String("out")) {
        return mlt_keyframe_cubic_out;
    }
    if (ease == QLatin1String("in")) {
        return mlt_keyframe_cubic_in;
    }
    return ease == QLatin1String("smooth") ? mlt_keyframe_smooth_natural : mlt_keyframe_linear;
}

/** Cuts [start, end) out of the clip at @p start on @p track like split does (linked audio is cut too), so an effect covers that
    range only; @p cid = the piece, or -1 after a failure (outcome filled). */
bool cutPiece(const std::shared_ptr<TimelineItemModel> &timeline, int track, int start, int end, Fun &undo, Fun &redo, OpOutcome &outcome, int &cid)
{
    cid = timeline->getClipByPosition(track, start);
    if (cid < 0) {
        return fail(outcome, QStringLiteral("start_f"), QStringLiteral("no clip on %1 at %2").arg(timeline->getTrackTagById(track)).arg(start));
    }
    if (timeline->getClipPosition(cid) < start) {
        if (!step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::requestClipCut(timeline, cid, start, u, r); })) {
            return fail(outcome, QStringLiteral("start_f"), QStringLiteral("Kdenlive refused to cut clip %1 at %2").arg(cid).arg(start));
        }
        cid = timeline->getClipByPosition(track, start);
    }
    if (timeline->getClipPosition(cid) + timeline->getClipPlaytime(cid) > end &&
        !step(undo, redo, [&](Fun &u, Fun &r) { return TimelineFunctions::requestClipCut(timeline, cid, end, u, r); })) {
        return fail(outcome, QStringLiteral("end_f"), QStringLiteral("Kdenlive refused to cut clip %1 at %2").arg(cid).arg(end));
    }
    return cid >= 0;
}

/** <property name=…>value</property> */
void addProperty(QDomDocument &doc, QDomElement &effect, const QString &name, const QString &value)
{
    QDomElement property = doc.createElement(QStringLiteral("property"));
    property.setAttribute(QStringLiteral("name"), name);
    property.appendChild(doc.createTextNode(value));
    effect.appendChild(property);
}

QString animValue(double value)
{
    return QString::number(value, 'g', 6);
}

/** Shake: a 1.08 Transform with decaying, alternating offsets (never past the overscan, so no edges show), still on the last frame. */
QString shakeRect(int in, int length, const QSize &frame)
{
    constexpr double Scale = 1.08;
    // Offsets in fractions of the overscan margin, cycling every 2 frames
    static const QPointF pattern[] = {{0.9, -0.4}, {-0.8, 0.6}, {0.6, 0.8}, {-0.9, -0.5}, {0.4, -0.9}, {-0.5, 0.7}};
    const mlt_rect still = zoomRect(Scale, 0.5, 0.5, frame);
    const double marginX = (frame.width() * Scale - frame.width()) / 2;
    const double marginY = (frame.height() * Scale - frame.height()) / 2;
    Mlt::Properties keys;
    const int last = in + length - 1;
    int k = 0;
    for (int pos = in; pos < last; pos += 2, ++k) {
        const double decay = 1.0 - double(pos - in) / double(length);
        const QPointF p = pattern[k % 6];
        mlt_rect r = still;
        r.x += qRound(p.x() * marginX * decay);
        r.y += qRound(p.y() * marginY * decay);
        keys.anim_set("rect", r, pos, 0, mlt_keyframe_linear);
    }
    keys.anim_set("rect", zoomRect(1, 0.5, 0.5, frame), last, 0, mlt_keyframe_linear);
    return QString::fromUtf8(keys.get("rect"));
}

bool visualPreset(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const QString preset = op.string(QStringLiteral("preset"));
    const int start = op.frame(QStringLiteral("start_f"));
    const int end = op.frame(QStringLiteral("end_f"));
    int cid = -1;
    if (!cutPiece(timeline, op.track, start, end, undo, redo, outcome, cid)) {
        return false;
    }
    // Clip effect positions and keyframes are producer frames: the piece's in point is its first frame on the timeline
    const int in = timeline->getClipIn(cid);
    const int last = in + (end - start) - 1;
    QDomDocument doc;
    QDomElement effects = doc.createElement(QStringLiteral("effects"));
    effects.setAttribute(QStringLiteral("parentIn"), in);
    auto addEffect = [&](const QString &id) {
        QDomElement effect = doc.createElement(QStringLiteral("effect"));
        effect.setAttribute(QStringLiteral("id"), id);
        effects.appendChild(effect);
        return effect;
    };
    if (preset.startsWith(QLatin1String("freeze"))) {
        // data/effects/freeze.xml: frame is an absolute producer frame (relative="false"); freeze_after holds it for the rest of the piece
        QDomElement freeze = addEffect(QStringLiteral("freeze"));
        addProperty(doc, freeze, QStringLiteral("frame"), QString::number(in));
        addProperty(doc, freeze, QStringLiteral("freeze_before"), QStringLiteral("0"));
        addProperty(doc, freeze, QStringLiteral("freeze_after"), QStringLiteral("1"));
        // data/effects/frei0r/frei0r_tint0r.xml: luminance mapped black..colour; amount is MLT 0..1 (animated, so an animation string)
        const bool red = preset == QLatin1String("freeze_red");
        QDomElement tint = addEffect(QStringLiteral("frei0r.tint0r"));
        // Colour is keyframable too. fromXml drops colours without an explicit position.
        addProperty(doc, tint, QStringLiteral("Map black to"), QString::number(in) + (red ? QStringLiteral("=0x1a0000ff") : QStringLiteral("=0x000000ff")));
        addProperty(doc, tint, QStringLiteral("Map white to"), QString::number(in) + (red ? QStringLiteral("=0xff3a2eff") : QStringLiteral("=0xffffffff")));
        addProperty(doc, tint, QStringLiteral("Tint amount"), QStringLiteral("%1=%2").arg(in).arg(animValue(red ? 0.7 : 1.0)));
    } else if (preset == QLatin1String("flash")) {
        // data/effects/brightness.xml: level 1 = unchanged; a bright pulse on the first frame fading back to 1 by the last
        QDomElement flash = addEffect(QStringLiteral("brightness"));
        const QString pulse = QStringLiteral("%1=%2").arg(in).arg(animValue(2.2));
        addProperty(doc, flash, QStringLiteral("level"), last > in ? QStringLiteral("%1;%2=1").arg(pulse).arg(last) : pulse);
    } else if (preset == QLatin1String("glitch")) {
        // data/effects/frei0r/frei0r_glitch0r.xml: frequency, block height, shift intensity, colour glitching, all MLT 0..1
        QDomElement glitch = addEffect(QStringLiteral("frei0r.glitch0r"));
        addProperty(doc, glitch, QStringLiteral("0"), QStringLiteral("%1=0.7").arg(in));
        addProperty(doc, glitch, QStringLiteral("1"), QStringLiteral("%1=0.08").arg(in));
        addProperty(doc, glitch, QStringLiteral("2"), QStringLiteral("%1=0.3").arg(in));
        addProperty(doc, glitch, QStringLiteral("3"), QStringLiteral("%1=0.6").arg(in));
    } else {
        // Kdenlive's Transform (data/effects/qtblend.xml), like zoom
        QDomElement shake = addEffect(QStringLiteral("qtblend"));
        addProperty(doc, shake, QStringLiteral("rect"), shakeRect(in, end - start, pCore->getCurrentFrameSize()));
    }
    doc.appendChild(effects);
    const auto stack = timeline->getClipEffectStackModel(cid);
    if (!stack || !step(undo, redo, [&](Fun &u, Fun &r) { return stack->copyXmlEffectWithUndo(effects, u, r); })) {
        return fail(outcome, QStringLiteral("preset"), QStringLiteral("Kdenlive could not add the %1 effects to clip %2").arg(preset).arg(cid));
    }
    outcome.created << cid;
    return true;
}

bool zoom(const std::shared_ptr<TimelineItemModel> &timeline, const Op &op, Fun &undo, Fun &redo, OpOutcome &outcome)
{
    const int start = op.frame(QStringLiteral("start_f"));
    const int end = op.frame(QStringLiteral("end_f"));
    int cid = -1;
    if (!cutPiece(timeline, op.track, start, end, undo, redo, outcome, cid)) {
        return false;
    }
    const QSize frame = pCore->getCurrentFrameSize();
    const double fx = op.number(QStringLiteral("focus_x"));
    const double fy = op.number(QStringLiteral("focus_y"));
    const mlt_rect still = zoomRect(1, fx, fy, frame);
    const mlt_rect zoomed = zoomRect(op.number(QStringLiteral("scale")), fx, fy, frame);
    const mlt_keyframe_type ease = easeType(op.string(QStringLiteral("ease")));
    const int rampIn = op.frame(QStringLiteral("ramp_in_f"));
    const int rampOut = op.frame(QStringLiteral("ramp_out_f"));
    // Clip effect keyframes are producer frames: the piece's in point is its first frame on the timeline. MLT writes the
    // animation string, so the easing types get MLT's own keyframe codes.
    const int in = timeline->getClipIn(cid);
    const int last = in + (end - start) - 1;
    Mlt::Properties keys;
    if (rampIn > 0) {
        keys.anim_set("rect", still, in, 0, ease);
        keys.anim_set("rect", zoomed, in + rampIn, 0, mlt_keyframe_linear);
    } else {
        keys.anim_set("rect", zoomed, in, 0, mlt_keyframe_linear);
    }
    if (rampOut > 0) {
        keys.anim_set("rect", zoomed, last - rampOut, 0, ease);
        keys.anim_set("rect", still, last, 0, mlt_keyframe_linear);
    }
    if (!addTransform(timeline, cid, keys, undo, redo)) {
        return fail(outcome, QStringLiteral("scale"), QStringLiteral("Kdenlive could not add the Transform effect to clip %1").arg(cid));
    }
    outcome.created << cid;
    return true;
}

} // namespace

bool step(Fun &undo, Fun &redo, const std::function<bool(Fun &, Fun &)> &request)
{
    // The innermost undo lambda runs last whenever the accumulated undo runs, so it tells whether the request already ran it
    auto rolledBack = std::make_shared<bool>(false);
    Fun localUndo = [rolledBack]() {
        *rolledBack = true;
        return true;
    };
    Fun localRedo = []() { return true; };
    if (!request(localUndo, localRedo)) {
        if (!*rolledBack) {
            localUndo();
        }
        return false;
    }
    UPDATE_UNDO_REDO_NOLOCK(localRedo, localUndo, undo, redo);
    return true;
}

OpFn find(const QString &type)
{
    static const QHash<QString, OpFn> ops{{QStringLiteral("cut_range"), cutRange},   {QStringLiteral("split"), split},
                                          {QStringLiteral("trim"), trim},            {QStringLiteral("move"), move},
                                          {QStringLiteral("insert_clip"), insertClip}, {QStringLiteral("add_music"), addMusic},
                                          {QStringLiteral("title_card"), titleCard}, {QStringLiteral("caption"), caption},
                                          {QStringLiteral("pov_placeholder"), addPov}, {QStringLiteral("pov_switch"), addPov},
                                          {QStringLiteral("add_subtitles"), addSubtitles}, {QStringLiteral("clear_subtitles"), clearSubtitles},
                                          {QStringLiteral("zoom"), zoom}, {QStringLiteral("visual_preset"), visualPreset},
                                          {QStringLiteral("day_counter"), dayCounter}, {QStringLiteral("callout"), callout}};
    return ops.value(type, nullptr);
}

} // namespace ContextCut::TimelineOps
