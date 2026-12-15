/*
    SPDX-FileCopyrightText: 2026 ContextCut contributors
    SPDX-License-Identifier: GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#pragma once

namespace ContextCut {
class AiBridgeServer;
}

/** @brief Registers the AI bridge's batch editing, validation and status methods.
    Each applied batch is exactly one labelled undo step; a failing op undoes the whole batch. */
namespace ContextCut::BatchApplier {

void registerMethods(AiBridgeServer &server);

} // namespace ContextCut::BatchApplier
