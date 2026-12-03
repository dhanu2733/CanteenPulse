package com.canteenpulse.student.ui

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val clockFormatter = DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())
private val dayFormatter = DateTimeFormatter.ofPattern("EEE d MMM").withZone(ZoneId.systemDefault())

/** Render an ISO-8601 UTC timestamp as local clock time. */
fun String?.asClockTime(): String {
    if (this.isNullOrBlank()) return "—"
    return runCatching { clockFormatter.format(OffsetDateTime.parse(this).toInstant()) }.getOrDefault("—")
}

fun String?.asShortDay(): String {
    if (this.isNullOrBlank()) return "—"
    return runCatching { dayFormatter.format(OffsetDateTime.parse(this).toInstant()) }.getOrDefault(this)
}

/** Meal period for the current local time, used to preselect the menu tab. */
fun currentMealPeriod(): String {
    val hour = java.time.LocalTime.now().hour
    return when {
        hour < 11 -> "breakfast"
        hour < 15 -> "lunch"
        hour < 18 -> "snack"
        else -> "dinner"
    }
}
