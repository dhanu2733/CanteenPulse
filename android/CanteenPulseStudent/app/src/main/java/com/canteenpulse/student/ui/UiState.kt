package com.canteenpulse.student.ui

/** Generic async UI state so screens render loading, empty, error and content explicitly. */
sealed interface UiState<out T> {
    data object Loading : UiState<Nothing>
    data class Success<T>(val data: T) : UiState<T>
    data class Error(val message: String) : UiState<Nothing>
}

fun Double?.asMinutes(): String =
    if (this == null) "—" else String.format("%.1f min", this)

fun Double?.asPercent(): String =
    if (this == null) "—" else String.format("%.1f%%", this)

fun String.titleCase(): String =
    replaceFirstChar { if (it.isLowerCase()) it.titlecase() else it.toString() }
