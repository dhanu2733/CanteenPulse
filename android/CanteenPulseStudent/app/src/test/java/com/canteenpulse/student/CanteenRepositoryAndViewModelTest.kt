package com.canteenpulse.student

import com.canteenpulse.student.data.CanteenRepository
import com.canteenpulse.student.data.SessionPreferences
import com.canteenpulse.student.data.SessionStore
import com.canteenpulse.student.data.remote.BestTimesDto
import com.canteenpulse.student.data.remote.CanteenPulseApi
import com.canteenpulse.student.data.remote.HealthReadyDto
import com.canteenpulse.student.data.remote.HourlyPointDto
import com.canteenpulse.student.data.remote.LoginRequest
import com.canteenpulse.student.data.remote.LoginResponseDto
import com.canteenpulse.student.data.remote.MenuEntryDto
import com.canteenpulse.student.data.remote.PredictionDto
import com.canteenpulse.student.data.remote.QueueCurrentDto
import com.canteenpulse.student.data.remote.QueueHistoryDto
import com.canteenpulse.student.data.remote.QueueObservationDto
import com.canteenpulse.student.data.remote.QueueStatsDto
import com.canteenpulse.student.data.remote.RegisterRequest
import com.canteenpulse.student.data.remote.UserDto
import com.canteenpulse.student.data.remote.VisitWindowDto
import com.canteenpulse.student.data.remote.WaitStatsDto
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.UiState
import com.canteenpulse.student.ui.navigation.Routes
import com.canteenpulse.student.ui.navigation.resolveStartDestination
import com.canteenpulse.student.ui.viewmodel.AnalyticsViewModel
import com.canteenpulse.student.ui.viewmodel.HomeViewModel
import com.canteenpulse.student.ui.viewmodel.LoginViewModel
import com.canteenpulse.student.ui.viewmodel.MenuViewModel
import com.canteenpulse.student.ui.viewmodel.QueueViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response
import java.io.IOException

private class FakeSessionPreferences : SessionPreferences {
    override var baseUrl: String = "http://10.0.2.2:8000"
    override var token: String? = null
    override var userName: String? = null
    override var userEmail: String? = null
    override var isGuest: Boolean = false
    override var themeMode: String = SessionStore.THEME_SYSTEM
    override var language: String = SessionStore.LANGUAGE_ENGLISH
    override val isSignedIn: Boolean get() = token != null

    override fun saveSession(token: String, name: String, email: String) {
        this.token = token
        this.userName = name
        this.userEmail = email
        this.isGuest = false
    }

    override fun saveGuest() {
        this.token = null
        this.userName = null
        this.userEmail = null
        this.isGuest = true
    }

    override fun logout() {
        this.token = null
        this.userName = null
        this.userEmail = null
        this.isGuest = false
    }
}

private class FakeCanteenPulseApi : CanteenPulseApi {
    var failQueueWith: Throwable? = null
    var failLoginWith: Throwable? = null
    var failMealsWith: Throwable? = null
    var failStatsWith: Throwable? = null
    var emptyMeals: Boolean = false

    val sampleQueue = QueueCurrentDto(
        canteenId = 1,
        observation = QueueObservationDto(
            id = 1,
            observedAt = "2026-12-03T12:00:00Z",
            queueLength = 12,
            activeCounters = 3,
            availableStaff = 4,
            avgServiceTimeSec = 40.0,
            mealPeriod = "lunch",
            source = "manual",
        ),
        prediction = PredictionDto(
            remainingWaitSeconds = 180,
            remainingWaitMinutes = 3.0,
            confidenceLowerSeconds = 140,
            confidenceUpperSeconds = 220,
            crowdLevel = "low",
            modelName = "linear_regression",
            modelVersion = "20261202T174312Z",
            isFallback = false,
            trainingSamples = 541,
        ),
        crowdLevel = "low",
        isStale = false,
        sourceNotice = "Queue conditions are entered manually by canteen staff.",
    )

    override suspend fun login(body: LoginRequest): LoginResponseDto {
        failLoginWith?.let { throw it }
        return LoginResponseDto(
            accessToken = "jwt-token-123",
            tokenType = "bearer",
            expiresIn = 7200,
            user = UserDto(id = 2, email = body.email, fullName = "Asha Student", role = "student"),
        )
    }

    override suspend fun register(body: RegisterRequest): UserDto =
        UserDto(id = 3, email = body.email, fullName = body.fullName, role = body.role)

    override suspend fun currentQueue(): QueueCurrentDto {
        failQueueWith?.let { throw it }
        return sampleQueue
    }

    override suspend fun queueHistory(days: Int): QueueHistoryDto = QueueHistoryDto(
        days = days,
        hourly = listOf(HourlyPointDto("2026-12-03", 12, "12:00", 12.0, 18, 3.0, 4)),
        totalObservations = 4,
    )

    override suspend fun bestTimes(limit: Int): BestTimesDto = BestTimesDto(
        windows = listOf(
            VisitWindowDto(
                start = "11:00",
                end = "11:30",
                timeLabel = "11:00",
                dayLabel = "today",
                expectedWaitMinutes = 2.1,
                expectedQueueLength = 6.0,
                crowdLevel = "low",
                samples = 12,
                reliable = true,
                method = "historical",
            )
        )
    )

    override suspend fun queueStats(days: Int): QueueStatsDto {
        failStatsWith?.let { throw it }
        return QueueStatsDto(
            serviceRecords = 24,
            waitingTime = WaitStatsDto(n = 24, mean = 3.8, median = 3.5, p90 = 5.4),
            definition = "service_start - arrival",
        )
    }

    override suspend fun meals(mealPeriod: String?): List<MenuEntryDto> {
        failMealsWith?.let { throw it }
        if (emptyMeals) return emptyList()
        return listOf(
            MenuEntryDto(
                menuId = 1,
                date = "2026-12-03",
                mealPeriod = mealPeriod ?: "lunch",
                foodItemId = 1,
                name = "Veg Biryani",
                category = "main",
                price = 75.0,
                isAvailable = true,
                isVegetarian = true,
            )
        )
    }

    override suspend fun health(): HealthReadyDto = HealthReadyDto(status = "ready", database = true)
}

@OptIn(ExperimentalCoroutinesApi::class)
class CanteenRepositoryAndViewModelTest {

    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `repository parses API error envelope and network errors cleanly`() = runTest(testDispatcher) {
        val store = FakeSessionPreferences()
        val api = FakeCanteenPulseApi()
        val repo = CanteenRepository(store, api)

        val errBody = """{"error":{"code":401,"message":"Invalid email or password"}}"""
            .toResponseBody("application/json".toMediaType())
        api.failLoginWith = HttpException(Response.error<LoginResponseDto>(401, errBody))

        val authResult = repo.login("student@campus.edu", "wrong")
        assertTrue(authResult.isFailure)
        assertEquals("Invalid email or password", authResult.exceptionOrNull()?.message)

        api.failQueueWith = IOException("Connection refused")
        val netResult = repo.currentQueue()
        assertTrue(netResult.isFailure)
        assertTrue(netResult.exceptionOrNull()?.message?.contains("Cannot reach the canteen service") == true)
    }

    @Test
    fun `login viewmodel handles validation, sign in, and guest flow`() = runTest(testDispatcher) {
        val store = FakeSessionPreferences()
        val repo = CanteenRepository(store, FakeCanteenPulseApi())
        val vm = LoginViewModel(repo, store)

        vm.login("", "")
        assertFalse(vm.authenticated)
        assertEquals("Enter both your email and password.", vm.error)

        vm.login("student@campus.edu", "Student@12345")
        advanceUntilIdle()
        assertTrue(vm.authenticated)
        assertEquals("jwt-token-123", store.token)
        assertEquals("Asha Student", store.userName)

        store.logout()
        assertFalse(store.isSignedIn)
        vm.continueAsGuest()
        assertTrue(store.isGuest)
    }

    @Test
    fun `home and queue viewmodels transition through loading, success, and error states`() = runTest(testDispatcher) {
        val api = FakeCanteenPulseApi()
        val repo = CanteenRepository(FakeSessionPreferences(), api)

        val homeVm = HomeViewModel(repo)
        assertTrue(homeVm.state is UiState.Loading)
        advanceUntilIdle()
        assertTrue(homeVm.state is UiState.Success)
        val homeData = (homeVm.state as UiState.Success).data
        assertEquals(12, homeData.queue.observation?.queueLength)
        assertEquals(1, homeData.windows.size)
        assertEquals("Veg Biryani", homeData.menu.first().name)

        api.failQueueWith = IOException("timeout")
        val queueVm = QueueViewModel(repo)
        assertTrue(queueVm.state is UiState.Loading)
        advanceUntilIdle()
        assertTrue(queueVm.state is UiState.Error)

        api.failQueueWith = null
        queueVm.refresh()
        advanceUntilIdle()
        assertTrue(queueVm.state is UiState.Success)
    }

    @Test
    fun `menu and analytics viewmodels handle filters, empty state, and errors`() = runTest(testDispatcher) {
        val api = FakeCanteenPulseApi()
        val repo = CanteenRepository(FakeSessionPreferences(), api)

        val menuVm = MenuViewModel(repo)
        advanceUntilIdle()
        assertTrue(menuVm.state is UiState.Success)
        assertEquals(1, (menuVm.state as UiState.Success).data.size)

        api.emptyMeals = true
        menuVm.selectPeriod("dinner")
        advanceUntilIdle()
        assertEquals("dinner", menuVm.selectedPeriod)
        assertTrue((menuVm.state as UiState.Success).data.isEmpty())

        api.failStatsWith = IOException("unavailable")
        val analyticsVm = AnalyticsViewModel(repo)
        advanceUntilIdle()
        assertTrue(analyticsVm.state is UiState.Error)

        api.failStatsWith = null
        analyticsVm.selectWindow(14)
        advanceUntilIdle()
        assertEquals(14, analyticsVm.windowDays)
        assertTrue(analyticsVm.state is UiState.Success)
    }

    @Test
    fun `navigation start destination and localization resolve accurately`() {
        assertEquals(Routes.LOGIN, resolveStartDestination(isSignedIn = false, isGuest = false))
        assertEquals(Routes.MAIN, resolveStartDestination(isSignedIn = true, isGuest = false))
        assertEquals(Routes.MAIN, resolveStartDestination(isSignedIn = false, isGuest = true))

        assertEquals("Low crowd", AppStrings.forLanguage(SessionStore.LANGUAGE_ENGLISH).crowdLabel("low"))
        assertEquals("कम भीड़", AppStrings.forLanguage(SessionStore.LANGUAGE_HINDI).crowdLabel("low"))
        assertEquals("कतार", AppStrings.forLanguage(SessionStore.LANGUAGE_HINDI).tabQueue)
        assertNull(FakeSessionPreferences().token)
    }
}
