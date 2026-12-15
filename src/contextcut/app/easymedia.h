/*
    SPDX-FileCopyrightText: 2026 ContextCut
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

class MainWindow;

namespace ContextCut {

/** Easy mode "Tư liệu" header on top of the native project Bin.
 *  easy=true: add a header (title, Create Folder, Add Clip, search, icon/tree toggle)
 *  that drives the Bin's own actions and search line. easy=false: remove it and
 *  restore the user's view mode, binMode setting and native search widget. */
void setEasyMedia(MainWindow *window, bool easy);

} // namespace ContextCut
