package com.canteenpulse.student.data.remote

import com.google.gson.annotations.SerializedName

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------
data class LoginRequest(val email: String, val password: String)

data class RegisterRequest(
    val email: String,
    val password: String,
    @SerializedName("full_name") val fullName: String,
    val role: String = "student",
)

data class UserDto(
    val id: Int,
    val email: String,
    @SerializedName("full_name") val fullName: String,
    val role: String,
)

data class LoginResponseDto(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("token_type") val tokenType: String,
    @SerializedName("expires_in") val expiresIn: Int,
    val user: UserDto,
)

// ---------------------------------------------------------------------------
// Queue
// ---------------------------------------------------------------------------
data class QueueObservationDto(
    val id: Int,
    @SerializedName("observed_at") val observedAt: String,
    @SerializedName("queue_length") val queueLength: Int,
    @SerializedName("active_counters") val activeCounters: Int,
    @SerializedName("available_staff") val availableStaff: Int,
    @SerializedName("recent_avg_service_time_sec") val avgServiceTimeSec: Double,
    @SerializedName("meal_period") val mealPeriod: String,
    val source: String,
    @SerializedName("is_demo") val isDemo: Boolean = false,
)

data class PredictionDto(
    @SerializedName("estimated_remaining_wait_seconds") val remainingWaitSeconds: Int,
    @SerializedName("estimated_remaining_wait_minutes") val remainingWaitMinutes: Double,
    @SerializedName("confidence_lower_seconds") val confidenceLowerSeconds: Int,
    @SerializedName("confidence_upper_seconds") val confidenceUpperSeconds: Int,
    @SerializedName("crowd_level") val crowdLevel: String,
    @SerializedName("model_name") val modelName: String,
    @SerializedName("model_version") val modelVersion: String,
    @SerializedName("is_fallback") val isFallback: Boolean,
    @SerializedName("n_training_samples") val trainingSamples: Int,
)

data class VisitWindowDto(
    val start: String,
    val end: String,
    @SerializedName("time_label") val timeLabel: String,
    @SerializedName("day_label") val dayLabel: String,
    @SerializedName("expected_wait_minutes") val expectedWaitMinutes: Double,
    @SerializedName("expected_queue_length") val expectedQueueLength: Double,
    @SerializedName("crowd_level") val crowdLevel: String,
    @SerializedName("n_samples") val samples: Int,
    val reliable: Boolean,
    val method: String,
)

data class BestTimesDto(val windows: List<VisitWindowDto> = emptyList(), val note: String = "")

data class QueueCurrentDto(
    @SerializedName("canteen_id") val canteenId: Int,
    val observation: QueueObservationDto? = null,
    val prediction: PredictionDto? = null,
    @SerializedName("crowd_level") val crowdLevel: String? = null,
    @SerializedName("label_rule") val labelRule: String = "",
    @SerializedName("is_stale") val isStale: Boolean = true,
    @SerializedName("age_minutes") val ageMinutes: Double? = null,
    @SerializedName("stale_after_minutes") val staleAfterMinutes: Int = 30,
    @SerializedName("recommended_visit") val recommendedVisit: VisitWindowDto? = null,
    @SerializedName("source_notice") val sourceNotice: String = "",
)

data class HourlyPointDto(
    val date: String,
    val hour: Int,
    val label: String,
    @SerializedName("avg_queue_length") val avgQueueLength: Double,
    @SerializedName("max_queue_length") val maxQueueLength: Int,
    @SerializedName("avg_remaining_wait_minutes") val avgRemainingWaitMinutes: Double? = null,
    val observations: Int,
)

data class DailyPointDto(
    val date: String,
    val observations: Int,
    @SerializedName("avg_queue_length") val avgQueueLength: Double,
    @SerializedName("max_queue_length") val maxQueueLength: Int,
)

data class QueueHistoryDto(
    val days: Int = 0,
    val hourly: List<HourlyPointDto> = emptyList(),
    val daily: List<DailyPointDto> = emptyList(),
    @SerializedName("total_observations") val totalObservations: Int = 0,
    val note: String = "",
)

data class WaitStatsDto(
    val n: Int = 0,
    val mean: Double? = null,
    val median: Double? = null,
    val mode: Double? = null,
    @SerializedName("std_dev") val stdDev: Double? = null,
    val min: Double? = null,
    val max: Double? = null,
    val p90: Double? = null,
)

data class MealPeriodStatsDto(
    @SerializedName("meal_period") val mealPeriod: String,
    val n: Int,
    @SerializedName("mean_wait_minutes") val meanWaitMinutes: Double? = null,
    @SerializedName("median_wait_minutes") val medianWaitMinutes: Double? = null,
)

data class QueueStatsDto(
    @SerializedName("n_service_records") val serviceRecords: Int = 0,
    @SerializedName("waiting_time_minutes") val waitingTime: WaitStatsDto = WaitStatsDto(),
    @SerializedName("by_meal_period") val byMealPeriod: List<MealPeriodStatsDto> = emptyList(),
    val definition: String = "",
)

// ---------------------------------------------------------------------------
// Menu
// ---------------------------------------------------------------------------
data class MenuEntryDto(
    @SerializedName("menu_id") val menuId: Int? = null,
    val date: String,
    @SerializedName("meal_period") val mealPeriod: String,
    @SerializedName("food_item_id") val foodItemId: Int,
    val name: String,
    val category: String,
    val price: Double? = null,
    @SerializedName("is_available") val isAvailable: Boolean,
    @SerializedName("is_vegetarian") val isVegetarian: Boolean,
    @SerializedName("quantity_prepared") val quantityPrepared: Int? = null,
    @SerializedName("quantity_sold") val quantitySold: Int? = null,
)

// ---------------------------------------------------------------------------
// Misc
// ---------------------------------------------------------------------------
data class HealthReadyDto(
    val status: String,
    val database: Boolean,
)

data class ErrorBodyDto(val code: Int, val message: String)

data class ErrorEnvelopeDto(val error: ErrorBodyDto?)
