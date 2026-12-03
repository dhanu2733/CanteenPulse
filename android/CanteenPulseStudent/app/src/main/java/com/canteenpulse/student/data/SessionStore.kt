package com.canteenpulse.student.data

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit

/** Abstraction over session & preference storage so ViewModels and repositories are testable on JVM. */
interface SessionPreferences {
    var baseUrl: String
    var token: String?
    var userName: String?
    var userEmail: String?
    var isGuest: Boolean
    var themeMode: String
    var language: String
    val isSignedIn: Boolean

    fun saveSession(token: String, name: String, email: String)
    fun saveGuest()
    fun logout()
}

/** Persisted student session and preferences. Tokens live in app-private storage only. */
class SessionStore(context: Context) : SessionPreferences {

    private val prefs: SharedPreferences =
        context.getSharedPreferences("canteenpulse_session", Context.MODE_PRIVATE)

    override var baseUrl: String
        get() = prefs.getString(KEY_BASE_URL, null) ?: DEFAULT_BASE_URL
        set(value) = prefs.edit { putString(KEY_BASE_URL, value.trim()) }

    override var token: String?
        get() = prefs.getString(KEY_TOKEN, null)
        set(value) = prefs.edit { putString(KEY_TOKEN, value) }

    override var userName: String?
        get() = prefs.getString(KEY_NAME, null)
        set(value) = prefs.edit { putString(KEY_NAME, value) }

    override var userEmail: String?
        get() = prefs.getString(KEY_EMAIL, null)
        set(value) = prefs.edit { putString(KEY_EMAIL, value) }

    override var isGuest: Boolean
        get() = prefs.getBoolean(KEY_GUEST, false)
        set(value) = prefs.edit { putBoolean(KEY_GUEST, value) }

    override var themeMode: String
        get() = prefs.getString(KEY_THEME, THEME_SYSTEM) ?: THEME_SYSTEM
        set(value) = prefs.edit { putString(KEY_THEME, value) }

    override var language: String
        get() = prefs.getString(KEY_LANGUAGE, LANGUAGE_ENGLISH) ?: LANGUAGE_ENGLISH
        set(value) = prefs.edit { putString(KEY_LANGUAGE, value) }

    override fun saveSession(token: String, name: String, email: String) {
        prefs.edit {
            putString(KEY_TOKEN, token)
            putString(KEY_NAME, name)
            putString(KEY_EMAIL, email)
            putBoolean(KEY_GUEST, false)
        }
    }

    override fun saveGuest() {
        prefs.edit {
            remove(KEY_TOKEN)
            remove(KEY_NAME)
            remove(KEY_EMAIL)
            putBoolean(KEY_GUEST, true)
        }
    }

    override fun logout() {
        prefs.edit {
            remove(KEY_TOKEN)
            remove(KEY_NAME)
            remove(KEY_EMAIL)
            putBoolean(KEY_GUEST, false)
        }
    }

    override val isSignedIn: Boolean get() = token != null

    companion object {
        private const val KEY_BASE_URL = "base_url"
        private const val KEY_TOKEN = "access_token"
        private const val KEY_NAME = "user_name"
        private const val KEY_EMAIL = "user_email"
        private const val KEY_GUEST = "guest"
        private const val KEY_THEME = "theme_mode"
        private const val KEY_LANGUAGE = "language"

        const val THEME_SYSTEM = "system"
        const val THEME_LIGHT = "light"
        const val THEME_DARK = "dark"

        const val LANGUAGE_ENGLISH = "en"
        const val LANGUAGE_HINDI = "hi"

        /** Overwritten at build time; see app/build.gradle.kts. Falls back for previews. */
        var DEFAULT_BASE_URL: String = "http://10.0.2.2:8000"
    }
}
