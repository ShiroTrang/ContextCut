/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "opregistry.h"

#include <QJsonArray>
#include <climits>

namespace ContextCut::OpRegistry {

namespace {

constexpr double MaxFrame = INT_MAX;
constexpr int MaxSubtitleItems = 5000;

ParamSpec frame(const QString &name, bool required, const QString &description)
{
    return {name, ParamType::Frame, required, description, 0, MaxFrame};
}

ParamSpec text(const QString &name, bool required, int maxLength, const QString &description)
{
    return {name, ParamType::String, required, description, required ? 1.0 : 0.0, double(maxLength)};
}

ParamSpec track(const QString &name, bool required, const QString &description)
{
    return {name, ParamType::Track, required, description};
}

ParamSpec choice(const QString &name, const QStringList &values, const QString &description)
{
    ParamSpec spec{name, ParamType::Enum, false, description};
    spec.values = values;
    spec.defaultValue = values.first();
    return spec;
}

QList<OpSpec> buildSpecs()
{
    const ParamSpec reason = text(QStringLiteral("reason"), false, 500, QStringLiteral("One sentence: why this edit (shown to the user)"));
    const ParamSpec clipId{QStringLiteral("clip_id"), ParamType::Clip, true, QStringLiteral("Timeline clip id from get_timeline")};
    const ParamSpec source{QStringLiteral("source"), ParamType::Source, true, QStringLiteral("Bin clip id (string) from list_sources / list_recordings")};
    const QString textTrack = QStringLiteral("Video track for the text; default: the unlocked video track named Chữ/Text/Title, else the top video track");

    ParamSpec audio{QStringLiteral("audio"), ParamType::Bool, false, QStringLiteral("Also place the source's audio (default true)")};
    audio.defaultValue = true;
    ParamSpec audioStream{QStringLiteral("audio_stream"), ParamType::Int, false,
                          QStringLiteral("MLT audio stream index as in list_recordings audio_streams[].index; default: the clip's default stream"), 0,
                          1000};
    ParamSpec gain{QStringLiteral("gain_db"), ParamType::Number, false, QStringLiteral("Music volume change in dB, -60..20 (default 0)"), -60, 20};
    gain.defaultValue = 0;
    ParamSpec clipGain = gain;
    clipGain.description = QStringLiteral("Volume change for the inserted audio clip in dB, -60..20 (default 0)");
    ParamSpec musicIn = frame(QStringLiteral("in_f"), false, QStringLiteral("First source frame used (default 0)"));
    musicIn.defaultValue = 0;
    ParamSpec uppercase{QStringLiteral("uppercase"), ParamType::Bool, false, QStringLiteral("Write the whole line in capitals (default false)")};
    uppercase.defaultValue = false;
    ParamSpec label{QStringLiteral("label"), ParamType::Bool, false, QStringLiteral("Prefix \"<speaker>: \" when speaker is set (default true)")};
    label.defaultValue = true;
    const ParamSpec items{QStringLiteral("items"), ParamType::Items, true,
                          QStringLiteral("Subtitle lines [{start_f, end_f, text (1..500, \n = new line), speaker?}] in timeline frames; lines must "
                                         "not overlap each other or existing subtitles on the layer"),
                          1, double(MaxSubtitleItems)};
    ParamSpec subtitleLayer{QStringLiteral("layer"), ParamType::Int, false, QStringLiteral("Subtitle layer (default 0)"), 0, 100};
    subtitleLayer.defaultValue = 0;
    ParamSpec scale{QStringLiteral("scale"), ParamType::Number, false, QStringLiteral("Zoom factor 1.05..4 (default 1.2)"), 1.05, 4};
    scale.defaultValue = 1.2;
    ParamSpec focusX{QStringLiteral("focus_x"), ParamType::Number, false,
                     QStringLiteral("Point of the frame that stays still while zooming: 0 = left edge .. 1 = right edge (default 0.5)"), 0, 1};
    focusX.defaultValue = 0.5;
    ParamSpec focusY{QStringLiteral("focus_y"), ParamType::Number, false, QStringLiteral("Same for height: 0 = top .. 1 = bottom (default 0.5)"), 0, 1};
    focusY.defaultValue = 0.5;
    ParamSpec rampOut = frame(QStringLiteral("ramp_out_f"), false, QStringLiteral("Frames to zoom back out before end_f (default 0 = cut back at end_f)"));
    rampOut.defaultValue = 0;
    ParamSpec presetChoice{QStringLiteral("preset"), ParamType::Enum, true,
                           QStringLiteral("freeze_red | freeze_bw | flash | glitch | shake")};
    presetChoice.values = QStringList{QStringLiteral("freeze_red"), QStringLiteral("freeze_bw"), QStringLiteral("flash"), QStringLiteral("glitch"),
                                      QStringLiteral("shake")};

    const ParamSpec dayNumber{QStringLiteral("day"), ParamType::Int, true, QStringLiteral("Day number shown as \"DAY N\", 1..999999"), 1, 999999};
    ParamSpec calloutKind{QStringLiteral("kind"), ParamType::Enum, true, QStringLiteral("frame: outline around rect; arrow: arrow inside rect")};
    calloutKind.values = QStringList{QStringLiteral("frame"), QStringLiteral("arrow")};
    const ParamSpec calloutRect{QStringLiteral("rect"), ParamType::Items, true,
                                QStringLiteral("[x, y, w, h] as fractions 0..1 of the frame (not pixels), x + w <= 1, y + h <= 1; at least about "
                                               "6% of the frame height on each side"),
                                4, 4};

    const ParamSpec pov = text(QStringLiteral("pov"), true, 0, QStringLiteral("Registered POV name"));
    const ParamSpec povColor = text(QStringLiteral("color"), true, 7, QStringLiteral("Registered POV colour #RRGGBB"));
    const ParamSpec povStart = frame(QStringLiteral("start_f"), true, QStringLiteral("First frame on the main timeline"));
    const ParamSpec povEnd = frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline frame after the range (> start_f)"));
    const ParamSpec povReason = text(QStringLiteral("reason"), true, 500, reason.description);
    ParamSpec allowCut = text(QStringLiteral("allow_cut"), false, 500, QStringLiteral("Reason for deliberately crossing a protected cut point"));
    allowCut.min = 1;
    ParamSpec povTrack = track(QStringLiteral("track"), false, QStringLiteral("Visible unlocked video track for the POV (default V2)"));
    povTrack.defaultValue = QStringLiteral("V2");
    ParamSpec povLabelTrack = track(QStringLiteral("label_track"), false, QStringLiteral("Visible unlocked video track above track (default V3)"));
    povLabelTrack.defaultValue = QStringLiteral("V3");

    return {
        {QStringLiteral("cut_range"),
         QStringLiteral("Remove [start_f, end_f) from every unlocked track and close the gap (ripple delete); guides after it move back when no "
                        "track is locked"),
         {frame(QStringLiteral("start_f"), true, QStringLiteral("First timeline frame removed")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("First timeline frame kept after the cut (> start_f)")), reason}},
        {QStringLiteral("split"),
         QStringLiteral("Cut a clip (and its linked audio/video) in two at a timeline frame; created = the right-hand halves"),
         {clipId, frame(QStringLiteral("at_f"), true, QStringLiteral("Timeline frame strictly inside the clip")), reason}},
        {QStringLiteral("trim"),
         QStringLiteral("Move a clip's edges on the timeline (the source in point follows the left edge); linked audio/video with the same edge "
                        "follows"),
         {clipId, frame(QStringLiteral("start_f"), false, QStringLiteral("New left edge (timeline frame); default unchanged")),
          frame(QStringLiteral("end_f"), false, QStringLiteral("New right edge, exclusive; default unchanged")), reason}},
        {QStringLiteral("move"),
         QStringLiteral("Move a clip so it starts at at_f; its group (linked audio/video) moves by the same offset; the destination must be free"),
         {clipId, frame(QStringLiteral("at_f"), true, QStringLiteral("New start frame")),
          track(QStringLiteral("track"), false, QStringLiteral("Destination track, same kind as the clip; default unchanged")), reason}},
        {QStringLiteral("insert_clip"),
         QStringLiteral("Place source frames [in_f, out_f) at at_f into free space on a track (no ripple); on a video track the audio goes to "
                        "audio_track, linked; never asks to create tracks"),
         {source, frame(QStringLiteral("in_f"), true, QStringLiteral("First source frame (project fps)")),
          frame(QStringLiteral("out_f"), true, QStringLiteral("Source frame after the last one used (> in_f)")),
          track(QStringLiteral("track"), true, QStringLiteral("Video track (picture, plus audio below) or audio track (audio only)")),
          frame(QStringLiteral("at_f"), true, QStringLiteral("Timeline start frame")),
          track(QStringLiteral("audio_track"), false, QStringLiteral("Audio track for the sound; default: the audio track paired with track")),
          audioStream, audio, clipGain, reason}},
        {QStringLiteral("add_music"),
         QStringLiteral("Place the audio of a source (music, SFX) at at_f on the music track, optionally with a volume change"),
         {source, frame(QStringLiteral("at_f"), true, QStringLiteral("Timeline start frame")), musicIn,
          frame(QStringLiteral("out_f"), false, QStringLiteral("Source frame after the last one used; default: end of the source")),
          track(QStringLiteral("track"), false, QStringLiteral("Audio track; default: the unlocked audio track named Nhạc/Nhạc/SFX/Music")), gain,
          reason}},
        {QStringLiteral("title_card"),
         QStringLiteral("Full-screen text card (new title clip in the bin): white text centred on black or dimmed background"),
         {text(QStringLiteral("text"), true, 200, QStringLiteral("Text, e.g. \"Trong lúc đó:\"; \\n for a new line")),
          frame(QStringLiteral("start_f"), true, QStringLiteral("Timeline start frame")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline end frame, exclusive (> start_f)")), track(QStringLiteral("track"), false, textTrack),
          choice(QStringLiteral("style"), {QStringLiteral("black"), QStringLiteral("dim")}, QStringLiteral("black: opaque background; dim: video shows through")),
          reason}},
        {QStringLiteral("caption"),
         QStringLiteral("Short on-screen line (new title clip in the bin): white text with black outline at the bottom or top, or big yellow (pop)"),
         {text(QStringLiteral("text"), true, 300, QStringLiteral("Text; \\n for a new line")),
          frame(QStringLiteral("start_f"), true, QStringLiteral("Timeline start frame")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline end frame, exclusive (> start_f)")),
          text(QStringLiteral("speaker"), false, 60, QStringLiteral("Who says it; prefixed as \"<speaker>: \" unless label is false")),
          track(QStringLiteral("track"), false, textTrack),
          choice(QStringLiteral("style"), {QStringLiteral("bottom"), QStringLiteral("top"), QStringLiteral("pop")},
                 QStringLiteral("bottom/top: position; pop: big yellow text in the upper third")),
          text(QStringLiteral("color"), false, 7, QStringLiteral("Text colour #RRGGBB instead of the style's (e.g. per speaker)")), uppercase, label,
          reason}},
        {QStringLiteral("pov_placeholder"),
         QStringLiteral("Place a waiting title for the POV over [start_f, end_f) on a free video track"),
         {pov, povStart, povEnd, povColor, povTrack, povReason, allowCut}},
        {QStringLiteral("pov_switch"),
         QStringLiteral("Place synced POV video and a coloured border with a label over [start_f, end_f); replace a matching waiting title when present"),
         {pov, povStart, povEnd, povColor, povTrack, povLabelTrack, source,
          frame(QStringLiteral("in_f"), true, QStringLiteral("First synced frame in the POV source (project fps)")), povReason, allowCut}},
        {QStringLiteral("add_subtitles"),
         QStringLiteral("Add lines to the sequence's subtitle track (created if missing); created = the new subtitle ids"),
         {items, subtitleLayer, reason}},
        {QStringLiteral("clear_subtitles"),
         QStringLiteral("Remove the subtitles that start inside [start_f, end_f); put it before add_subtitles to replace a range in one undo step"),
         {frame(QStringLiteral("start_f"), true, QStringLiteral("First timeline frame")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline frame after the range (> start_f)")),
          {QStringLiteral("layer"), ParamType::Int, false, QStringLiteral("Only this subtitle layer (default: every layer)"), 0, 100}, reason}},
        {QStringLiteral("zoom"),
         QStringLiteral("Zoom into the picture over [start_f, end_f): cuts the video clip there and adds a keyframed Transform effect to the piece "
                        "(zoom in over ramp_in_f, hold, back out over ramp_out_f); created = the zoomed clip"),
         {frame(QStringLiteral("start_f"), true, QStringLiteral("First timeline frame of the zoom")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline frame after the zoom (> start_f); the range must lie inside one clip")),
          scale, focusX, focusY,
          frame(QStringLiteral("ramp_in_f"), false, QStringLiteral("Frames to zoom in from start_f (default about 0.2 s; 0 = cut straight in)")), rampOut,
          choice(QStringLiteral("ease"), {QStringLiteral("out"), QStringLiteral("in"), QStringLiteral("linear"), QStringLiteral("smooth")},
                 QStringLiteral("Motion of the ramps: out = fast then settling (cubic out), in = slow start, linear, smooth")),
          track(QStringLiteral("track"), false,
                QStringLiteral("Video track; default: the top unlocked video track whose clip at start_f comes from a video or image file "
                               "(titles and colours are skipped)")),
          reason}},
        {QStringLiteral("visual_preset"),
         QStringLiteral("Apply a picture preset to [start_f, end_f) of a video clip: cuts the clip (and its linked audio, sound unchanged) there and "
                        "adds the effects to the piece. freeze_red/freeze_bw hold the frame at start_f with a red or black-and-white tint, flash = "
                        "bright pulse fading back, glitch = row shifts and colour glitches, shake = short camera shake settling at end_f; "
                        "created = the piece"),
         {presetChoice, clipId, frame(QStringLiteral("start_f"), true, QStringLiteral("First timeline frame of the preset (inside the clip)")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline frame after the preset (> start_f, at most the clip end); shake needs 3+ frames")),
          reason}},
        {QStringLiteral("day_counter"),
         QStringLiteral("Series day badge (new title clip in the bin): compact high-contrast \"DAY N\" plate in a corner, at most 24% of the width "
                        "and 14% of the height, inside a 3% margin; created = the title clip"),
         {dayNumber, frame(QStringLiteral("start_f"), true, QStringLiteral("Timeline start frame")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline end frame, exclusive (> start_f)")), track(QStringLiteral("track"), false, textTrack),
          choice(QStringLiteral("style"), {QStringLiteral("top_left"), QStringLiteral("top_right"), QStringLiteral("bottom_left"), QStringLiteral("bottom_right")},
                 QStringLiteral("Corner of the frame")),
          reason}},
        {QStringLiteral("callout"),
         QStringLiteral("Point at something on screen (new title clip in the bin): unfilled highlight frame around rect, or an arrow inside rect whose "
                        "tip touches the edge or corner named by point, with an optional short label; everything is drawn inside rect; "
                        "created = the title clip"),
         {calloutKind, calloutRect, text(QStringLiteral("text"), false, 40, QStringLiteral("Short one-line label drawn inside rect (no new lines)")),
          choice(QStringLiteral("point"),
                 {QStringLiteral("down"), QStringLiteral("up"), QStringLiteral("left"), QStringLiteral("right"), QStringLiteral("down_left"),
                  QStringLiteral("down_right"), QStringLiteral("up_left"), QStringLiteral("up_right")},
                 QStringLiteral("Arrow only: where the tip points; place rect next to the target on that side")),
          frame(QStringLiteral("start_f"), true, QStringLiteral("Timeline start frame")),
          frame(QStringLiteral("end_f"), true, QStringLiteral("Timeline end frame, exclusive (> start_f)")), track(QStringLiteral("track"), false, textTrack),
          reason}},
    };
}

QString typeName(ParamType type)
{
    switch (type) {
    case ParamType::Frame:
        return QStringLiteral("frame");
    case ParamType::Int:
        return QStringLiteral("int");
    case ParamType::Number:
        return QStringLiteral("number");
    case ParamType::String:
        return QStringLiteral("string");
    case ParamType::Enum:
        return QStringLiteral("enum");
    case ParamType::Bool:
        return QStringLiteral("bool");
    case ParamType::Track:
        return QStringLiteral("track");
    case ParamType::Clip:
        return QStringLiteral("clip");
    case ParamType::Source:
        return QStringLiteral("source");
    case ParamType::Items:
        return QStringLiteral("items");
    }
    return QString();
}

} // namespace

const QList<OpSpec> &specs()
{
    static const QList<OpSpec> all = buildSpecs();
    return all;
}

const OpSpec *find(const QString &type)
{
    for (const OpSpec &spec : specs()) {
        if (spec.type == type) {
            return &spec;
        }
    }
    return nullptr;
}

QJsonObject listOperations()
{
    QJsonArray ops;
    for (const OpSpec &spec : specs()) {
        QJsonObject params;
        for (const ParamSpec &param : spec.params) {
            QJsonObject entry{{QStringLiteral("type"), typeName(param.type)},
                              {QStringLiteral("required"), param.required},
                              {QStringLiteral("description"), param.description}};
            const bool lengthRange = param.type == ParamType::String;
            const bool countRange = param.type == ParamType::Items;
            if (param.type == ParamType::Frame || param.type == ParamType::Int || param.type == ParamType::Number || lengthRange || countRange) {
                entry.insert(countRange ? QStringLiteral("min_items") : lengthRange ? QStringLiteral("min_length") : QStringLiteral("min"), param.min);
                if (param.max > 0) {
                    entry.insert(countRange ? QStringLiteral("max_items") : lengthRange ? QStringLiteral("max_length") : QStringLiteral("max"), param.max);
                }
            }
            if (!param.values.isEmpty()) {
                entry.insert(QStringLiteral("values"), QJsonArray::fromStringList(param.values));
            }
            if (!param.defaultValue.isUndefined()) {
                entry.insert(QStringLiteral("default"), param.defaultValue);
            }
            params.insert(param.name, entry);
        }
        ops.append(QJsonObject{{QStringLiteral("type"), spec.type}, {QStringLiteral("summary"), spec.summary}, {QStringLiteral("params"), params}});
    }
    return {{QStringLiteral("ops"), ops}};
}

} // namespace ContextCut::OpRegistry
