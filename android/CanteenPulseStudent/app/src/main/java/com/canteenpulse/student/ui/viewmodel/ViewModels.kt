package com.canteenpulse.student.ui.viewmodel

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.data.CanteenRepository
import com.canteenpulse.student.data.SessionPreferences
import com.canteenpulse.student.data.SessionStore
import com.canteenpulse.student.data.remote.MenuEntryDto
import com.canteenpulse.student.data.remote.QueueCurrentDto
import com.canteenpulse.student.data.remote.QueueHistoryDto
import com.canteenpulse.student.data.remote.QueueStatsDto
import com.canteenpulse.student.data.remote.VisitWindowDto
import com.canteenpulse.student.ui.UiState
import com.canteenpulse.student.ui.currentMealPeriod
import kotlinx.coroutines.launch

// ---------------------------------------------------------------------------
// Authentication
// ---------------------------------------------------------------------------
class LoginViewModel(
    private val repository: CanteenRepository,
    private val store: SessionPreferences,
) : ViewModel() {

    var isLoading by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set
    var authenticated by mutableStateOf(false)
        private set
    var statusMessage by mutableStateOf<String?>(null)
        private set
    var baseUrl by mutableStateOf(store.baseUrl)
        private set

    fun updateBaseUrl(value: String) {
        baseUrl = value
    }

    fun applyBaseUrl() {
        repository.updateBaseUrl(baseUrl)
        baseUrl = store.baseUrl
        statusMessage = "API address set to ${store.baseUrl}"
    }

    fun login(email: String, password: String) {
        if (email.isBlank() || password.isBlank()) {
            error = "Enter both your email and password."
            return
        }
        isLoading = true
        error = null
        viewModelScope.launch {
            repository.login(email.trim(), password)
                .onSuccess { response ->
                    store.saveSession(response.accessToken, response.user.fullName, response.user.email)
                    authenticated = true
                }
                .onFailure { error = it.message }
            isLoading = false
        }
    }

    fun register(fullName: String, email: String, password: String) {
        if (fullName.isBlank() || email.isBlank() || password.length < 8) {
            error = "Enter a name, an email and a password of at least 8 characters."
            return
        }
        isLoading = true
        error = null
        viewModelScope.launch {
            repository.register(email.trim(), password, fullName.trim())
                .onSuccess {
                    login(email, password)
                }
                .onFailure {
                    error = it.message
                    isLoading = false
                }
        }
    }

    fun continueAsGuest() {
        store.saveGuest()
        authenticated = true
    }
}

// ---------------------------------------------------------------------------
// Home
// ---------------------------------------------------------------------------
data class HomeUiModel(
    val queue: QueueCurrentDto,
    val windows: List<VisitWindowDto>,
    val menu: List<MenuEntryDto>,
)

class HomeViewModel(private val repository: CanteenRepository) : ViewModel() {

    var state by mutableStateOf<UiState<HomeUiModel>>(UiState.Loading)
        private set

    init {
        refresh()
    }

    fun refresh() {
        state = UiState.Loading
        viewModelScope.launch {
            val queue = repository.currentQueue()
            val windows = repository.bestTimes(3)
            val menu = repository.meals(currentMealPeriod())
            if (queue.isFailure) {
                state = UiState.Error(queue.exceptionOrNull()?.message ?: "Could not load the queue estimate.")
                return@launch
            }
            state = UiState.Success(
                HomeUiModel(
                    queue = queue.getOrThrow(),
                    windows = windows.getOrNull()?.windows.orEmpty(),
                    menu = menu.getOrDefault(emptyList()),
                )
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Queue
// ---------------------------------------------------------------------------
data class QueueUiModel(
    val queue: QueueCurrentDto,
    val windows: List<VisitWindowDto>,
    val history: QueueHistoryDto,
    val stats: QueueStatsDto,
)

class QueueViewModel(private val repository: CanteenRepository) : ViewModel() {

    var state by mutableStateOf<UiState<QueueUiModel>>(UiState.Loading)
        private set

    init {
        refresh()
    }

    fun refresh() {
        state = UiState.Loading
        viewModelScope.launch {
            val queue = repository.currentQueue()
            val windows = repository.bestTimes(5)
            val history = repository.queueHistory(7)
            val stats = repository.queueStats(7)
            if (queue.isFailure) {
                state = UiState.Error(queue.exceptionOrNull()?.message ?: "Could not load queue data.")
                return@launch
            }
            state = UiState.Success(
                QueueUiModel(
                    queue = queue.getOrThrow(),
                    windows = windows.getOrNull()?.windows.orEmpty(),
                    history = history.getOrDefault(QueueHistoryDto()),
                    stats = stats.getOrDefault(QueueStatsDto()),
                )
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Menu
// ---------------------------------------------------------------------------
class MenuViewModel(private val repository: CanteenRepository) : ViewModel() {

    var state by mutableStateOf<UiState<List<MenuEntryDto>>>(UiState.Loading)
        private set
    var selectedPeriod by mutableStateOf<String?>(currentMealPeriod())
        private set

    init {
        load(selectedPeriod)
    }

    fun selectPeriod(period: String?) {
        selectedPeriod = period
        load(period)
    }

    fun refresh() = load(selectedPeriod)

    private fun load(period: String?) {
        state = UiState.Loading
        viewModelScope.launch {
            repository.meals(period)
                .onSuccess { state = UiState.Success(it) }
                .onFailure { state = UiState.Error(it.message ?: "Could not load the menu.") }
        }
    }
}

// ---------------------------------------------------------------------------
// Analytics
// ---------------------------------------------------------------------------
data class AnalyticsUiModel(val stats: QueueStatsDto, val history: QueueHistoryDto)

class AnalyticsViewModel(private val repository: CanteenRepository) : ViewModel() {

    var state by mutableStateOf<UiState<AnalyticsUiModel>>(UiState.Loading)
        private set
    var windowDays by mutableStateOf(7)
        private set

    init {
        load(7)
    }

    fun selectWindow(days: Int) {
        windowDays = days
        load(days)
    }

    fun refresh() = load(windowDays)

    private fun load(days: Int) {
        state = UiState.Loading
        viewModelScope.launch {
            val stats = repository.queueStats(days)
            val history = repository.queueHistory(days)
            if (stats.isFailure) {
                state = UiState.Error(stats.exceptionOrNull()?.message ?: "Could not load analytics.")
                return@launch
            }
            state = UiState.Success(AnalyticsUiModel(stats.getOrThrow(), history.getOrDefault(QueueHistoryDto())))
        }
    }
}

// ---------------------------------------------------------------------------
// Profile
// ---------------------------------------------------------------------------
class ProfileViewModel(
    private val repository: CanteenRepository,
    private val store: SessionPreferences,
) : ViewModel() {

    var baseUrl by mutableStateOf(store.baseUrl)
        private set
    var connectionMessage by mutableStateOf<String?>(null)
        private set
    var isTesting by mutableStateOf(false)
        private set

    val userName: String get() = store.userName ?: "Guest student"
    val userEmail: String get() = store.userEmail ?: "Not signed in"
    val isGuest: Boolean get() = store.isGuest && !store.isSignedIn

    fun updateBaseUrl(value: String) {
        baseUrl = value
    }

    fun saveBaseUrl() {
        repository.updateBaseUrl(baseUrl)
        baseUrl = store.baseUrl
        connectionMessage = "Saved. Tap “Test connection” to verify."
    }

    fun testConnection() {
        isTesting = true
        connectionMessage = null
        viewModelScope.launch {
            repository.updateBaseUrl(baseUrl)
            repository.health()
                .onSuccess { connectionMessage = "Connected to the API (database: ${it.database})." }
                .onFailure { connectionMessage = it.message }
            isTesting = false
        }
    }

    fun setTheme(mode: String) = ServiceLocator.setTheme(mode)

    fun currentTheme(): String = store.themeMode

    fun setLanguage(code: String) = ServiceLocator.setLanguage(code)

    fun currentLanguage(): String = store.language

    fun logout() = store.logout()
}

// ---------------------------------------------------------------------------
// Factory
// ---------------------------------------------------------------------------
object AppViewModelFactory : ViewModelProvider.Factory {
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        val repository = ServiceLocator.repository
        val store = ServiceLocator.sessionStore
        val viewModel: ViewModel = when {
            modelClass.isAssignableFrom(LoginViewModel::class.java) -> LoginViewModel(repository, store)
            modelClass.isAssignableFrom(HomeViewModel::class.java) -> HomeViewModel(repository)
            modelClass.isAssignableFrom(QueueViewModel::class.java) -> QueueViewModel(repository)
            modelClass.isAssignableFrom(MenuViewModel::class.java) -> MenuViewModel(repository)
            modelClass.isAssignableFrom(AnalyticsViewModel::class.java) -> AnalyticsViewModel(repository)
            modelClass.isAssignableFrom(ProfileViewModel::class.java) -> ProfileViewModel(repository, store)
            else -> error("Unknown ViewModel class: ${modelClass.name}")
        }
        @Suppress("UNCHECKED_CAST")
        return viewModel as T
    }
}
