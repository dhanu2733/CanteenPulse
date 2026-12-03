package com.canteenpulse.student

import android.app.Application
import androidx.compose.runtime.mutableStateOf
import com.canteenpulse.student.data.CanteenRepository
import com.canteenpulse.student.data.SessionStore

/**
 * Minimal service locator: no dependency-injection framework, no leaked contexts.
 * One repository and one session store live for the process lifetime.
 */
object ServiceLocator {

    lateinit var sessionStore: SessionStore
        private set

    lateinit var repository: CanteenRepository
        private set

    val themeMode = mutableStateOf(SessionStore.THEME_SYSTEM)
    val language = mutableStateOf(SessionStore.LANGUAGE_ENGLISH)

    fun init(application: Application) {
        if (::sessionStore.isInitialized) return
        SessionStore.DEFAULT_BASE_URL = BuildConfig.API_BASE_URL
        sessionStore = SessionStore(application.applicationContext)
        repository = CanteenRepository(sessionStore)
        themeMode.value = sessionStore.themeMode
        language.value = sessionStore.language
    }

    fun setTheme(mode: String) {
        sessionStore.themeMode = mode
        themeMode.value = mode
    }

    fun setLanguage(code: String) {
        sessionStore.language = code
        language.value = code
    }
}
