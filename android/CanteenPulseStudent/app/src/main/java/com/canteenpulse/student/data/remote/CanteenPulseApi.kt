package com.canteenpulse.student.data.remote

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Query

/**
 * Retrofit definition of the endpoints used by the student client.
 *
 * Only read-only public endpoints plus authentication are used: the Android app has
 * no administrative rights, no machine-learning models and no database credentials.
 */
interface CanteenPulseApi {

    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): LoginResponseDto

    @POST("api/v1/auth/register")
    suspend fun register(@Body body: RegisterRequest): UserDto

    @GET("api/v1/queue/current")
    suspend fun currentQueue(): QueueCurrentDto

    @GET("api/v1/queue/history")
    suspend fun queueHistory(@Query("days") days: Int = 7): QueueHistoryDto

    @GET("api/v1/queue/best-times")
    suspend fun bestTimes(@Query("limit") limit: Int = 3): BestTimesDto

    @GET("api/v1/queue/stats")
    suspend fun queueStats(@Query("days") days: Int = 7): QueueStatsDto

    @GET("api/v1/meals")
    suspend fun meals(@Query("meal_period") mealPeriod: String? = null): List<MenuEntryDto>

    @GET("api/v1/health/ready")
    suspend fun health(): HealthReadyDto
}
