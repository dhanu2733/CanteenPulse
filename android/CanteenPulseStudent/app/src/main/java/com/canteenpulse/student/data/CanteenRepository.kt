package com.canteenpulse.student.data

import com.canteenpulse.student.data.remote.ApiFactory
import com.canteenpulse.student.data.remote.BestTimesDto
import com.canteenpulse.student.data.remote.CanteenPulseApi
import com.canteenpulse.student.data.remote.ErrorEnvelopeDto
import com.canteenpulse.student.data.remote.HealthReadyDto
import com.canteenpulse.student.data.remote.LoginResponseDto
import com.canteenpulse.student.data.remote.MenuEntryDto
import com.canteenpulse.student.data.remote.QueueCurrentDto
import com.canteenpulse.student.data.remote.QueueHistoryDto
import com.canteenpulse.student.data.remote.QueueStatsDto
import com.canteenpulse.student.data.remote.RegisterRequest
import com.google.gson.Gson
import retrofit2.HttpException
import java.io.IOException

class ApiException(message: String) : Exception(message)

/**
 * Single access point for backend data. Every call returns a [Result] so screens can
 * render explicit loading, empty and error states instead of crashing.
 */
class CanteenRepository(
    private val store: SessionPreferences,
    private val apiOverride: CanteenPulseApi? = null,
) {

    private val gson = Gson()
    private var baseUrl: String = store.baseUrl
    private var api: CanteenPulseApi = apiOverride ?: ApiFactory.create(baseUrl) { store.token }

    fun updateBaseUrl(newBaseUrl: String) {
        if (newBaseUrl.isBlank() || newBaseUrl == baseUrl) return
        baseUrl = newBaseUrl.trim().trimEnd('/')
        store.baseUrl = baseUrl
        if (apiOverride == null) {
            api = ApiFactory.create(baseUrl) { store.token }
        }
    }

    private suspend fun <T> safeCall(block: suspend () -> T): Result<T> = try {
        Result.success(block())
    } catch (exception: HttpException) {
        Result.failure(ApiException(parseMessage(exception)))
    } catch (exception: IOException) {
        Result.failure(
            ApiException(
                "Cannot reach the canteen service. Check the API address in Profile and that " +
                    "the backend is running."
            )
        )
    } catch (exception: Exception) {
        Result.failure(ApiException(exception.message ?: "Unexpected error"))
    }

    private fun parseMessage(exception: HttpException): String {
        val body = runCatching { exception.response()?.errorBody()?.string() }.getOrNull()
        val envelope = runCatching { gson.fromJson(body, ErrorEnvelopeDto::class.java) }.getOrNull()
        val message = envelope?.error?.message
        return when {
            !message.isNullOrBlank() -> message
            exception.code() == 401 -> "Your session expired. Please sign in again."
            exception.code() == 403 -> "This account is not allowed to perform that action."
            else -> "Request failed (HTTP ${exception.code()})"
        }
    }

    suspend fun login(email: String, password: String): Result<LoginResponseDto> =
        safeCall { api.login(com.canteenpulse.student.data.remote.LoginRequest(email, password)) }

    suspend fun register(email: String, password: String, fullName: String): Result<Unit> =
        safeCall { api.register(RegisterRequest(email, password, fullName)); Unit }

    suspend fun currentQueue(): Result<QueueCurrentDto> = safeCall { api.currentQueue() }

    suspend fun queueHistory(days: Int): Result<QueueHistoryDto> = safeCall { api.queueHistory(days) }

    suspend fun bestTimes(limit: Int = 3): Result<BestTimesDto> = safeCall { api.bestTimes(limit) }

    suspend fun queueStats(days: Int): Result<QueueStatsDto> = safeCall { api.queueStats(days) }

    suspend fun meals(mealPeriod: String?): Result<List<MenuEntryDto>> = safeCall { api.meals(mealPeriod) }

    suspend fun health(): Result<HealthReadyDto> = safeCall { api.health() }
}
