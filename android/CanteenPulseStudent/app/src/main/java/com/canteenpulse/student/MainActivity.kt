package com.canteenpulse.student

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.navigation.compose.rememberNavController
import com.canteenpulse.student.data.SessionStore
import com.canteenpulse.student.ui.navigation.CanteenPulseNavGraph
import com.canteenpulse.student.ui.theme.CanteenPulseTheme

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        ServiceLocator.init(application)

        setContent {
            val themeMode by ServiceLocator.themeMode
            val darkTheme = when (themeMode) {
                SessionStore.THEME_DARK -> true
                SessionStore.THEME_LIGHT -> false
                else -> isSystemInDarkTheme()
            }
            CanteenPulseTheme(darkTheme = darkTheme) {
                AppRoot()
            }
        }
    }
}

@Composable
private fun AppRoot() {
    val navController = rememberNavController()
    CanteenPulseNavGraph(navController = navController)
}
