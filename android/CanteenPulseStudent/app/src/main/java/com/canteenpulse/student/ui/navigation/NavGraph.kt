package com.canteenpulse.student.ui.navigation

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Insights
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Restaurant
import androidx.compose.material.icons.filled.Timer
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.screens.AnalyticsScreen
import com.canteenpulse.student.ui.screens.HomeScreen
import com.canteenpulse.student.ui.screens.LoginScreen
import com.canteenpulse.student.ui.screens.MenuScreen
import com.canteenpulse.student.ui.screens.ProfileScreen
import com.canteenpulse.student.ui.screens.QueueScreen

object Routes {
    const val LOGIN = "login"
    const val MAIN = "main"
}

fun resolveStartDestination(isSignedIn: Boolean, isGuest: Boolean): String =
    if (isSignedIn || isGuest) Routes.MAIN else Routes.LOGIN

@Composable
fun CanteenPulseNavGraph(navController: NavHostController) {
    val store = ServiceLocator.sessionStore
    val startDestination = resolveStartDestination(store.isSignedIn, store.isGuest)

    NavHost(navController = navController, startDestination = startDestination) {
        composable(Routes.LOGIN) {
            LoginScreen(
                onAuthenticated = {
                    navController.navigate(Routes.MAIN) {
                        popUpTo(Routes.LOGIN) { inclusive = true }
                    }
                }
            )
        }
        composable(Routes.MAIN) {
            MainShell(
                onLoggedOut = {
                    navController.navigate(Routes.LOGIN) {
                        popUpTo(Routes.MAIN) { inclusive = true }
                    }
                }
            )
        }
    }
}

private data class TabSpec(
    val label: String,
    val icon: androidx.compose.ui.graphics.vector.ImageVector,
)

@Composable
private fun MainShell(onLoggedOut: () -> Unit) {
    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    val strings = AppStrings.forLanguage(ServiceLocator.language.value)
    val tabs = listOf(
        TabSpec(strings.tabHome, Icons.Filled.Home),
        TabSpec(strings.tabQueue, Icons.Filled.Timer),
        TabSpec(strings.tabMenu, Icons.Filled.Restaurant),
        TabSpec(strings.tabTrends, Icons.Filled.Insights),
        TabSpec(strings.tabProfile, Icons.Filled.Person),
    )

    Scaffold(
        bottomBar = {
            NavigationBar {
                tabs.forEachIndexed { index, tab ->
                    NavigationBarItem(
                        selected = selectedTab == index,
                        onClick = { selectedTab = index },
                        icon = { Icon(tab.icon, contentDescription = tab.label) },
                        label = { Text(tab.label) },
                    )
                }
            }
        }
    ) { padding ->
        Box(Modifier.padding(padding)) {
            when (selectedTab) {
                0 -> HomeScreen(onOpenQueue = { selectedTab = 1 }, onOpenMenu = { selectedTab = 2 })
                1 -> QueueScreen()
                2 -> MenuScreen()
                3 -> AnalyticsScreen()
                else -> ProfileScreen(onLoggedOut = onLoggedOut)
            }
        }
    }
}
