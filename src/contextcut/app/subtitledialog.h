/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

class QWidget;

namespace ContextCut {

/**
 * Subtitle creation window (Figma "Tạo phụ đề", node 43:2074).
 *
 * One persistent, non-modal window per main window: calling this again raises the existing one and
 * refreshes its status. Closing only hides it; a running subtitle job keeps going in the background
 * and is cancelled cooperatively ("cancel\n" on stdin). Talks only to
 * `python -X utf8 -m contextcut_ai.subtitle_session` from the bundled venv. Model choice goes through
 * showModelPicker() parented to the main window.
 */
void showSubtitleDialog(QWidget *mainWindow);

} // namespace ContextCut
