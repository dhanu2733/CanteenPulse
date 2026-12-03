package com.canteenpulse.student.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.data.SessionStore
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.components.SectionHeader
import com.canteenpulse.student.ui.viewmodel.AppViewModelFactory
import com.canteenpulse.student.ui.viewmodel.ProfileViewModel

@Composable
fun ProfileScreen(
    onLoggedOut: () -> Unit,
    viewModel: ProfileViewModel = viewModel(factory = AppViewModelFactory),
) {
    var baseUrl by remember { mutableStateOf(viewModel.baseUrl) }
    var theme by remember { mutableStateOf(viewModel.currentTheme()) }
    var language by remember { mutableStateOf(viewModel.currentLanguage()) }
    val strings = AppStrings.forLanguage(ServiceLocator.language.value)

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        Text(strings.profileTitle, style = MaterialTheme.typography.headlineMedium)

        SectionHeader("Account")
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(viewModel.userName, style = MaterialTheme.typography.titleMedium)
                Text(
                    viewModel.userEmail,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (viewModel.isGuest) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Browsing as a guest. Sign in to keep preferences on this device.",
                        style = MaterialTheme.typography.labelSmall,
                    )
                }
            }
        }

        SectionHeader("Appearance")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(
                SessionStore.THEME_SYSTEM to "System",
                SessionStore.THEME_LIGHT to "Light",
                SessionStore.THEME_DARK to "Dark",
            ).forEach { (value, label) ->
                FilterChip(
                    selected = theme == value,
                    onClick = {
                        theme = value
                        viewModel.setTheme(value)
                    },
                    label = { Text(label) },
                )
            }
        }

        SectionHeader("Language")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(
                SessionStore.LANGUAGE_ENGLISH to "English",
                SessionStore.LANGUAGE_HINDI to "हिन्दी",
            ).forEach { (value, label) ->
                FilterChip(
                    selected = language == value,
                    onClick = {
                        language = value
                        viewModel.setLanguage(value)
                    },
                    label = { Text(label) },
                )
            }
        }
        Text(
            "Language preference is stored locally. Menu and queue text come from the canteen in English.",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 4.dp),
        )

        SectionHeader("Backend connection", "Point the app at the API on your network")
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(16.dp)) {
                OutlinedTextField(
                    value = baseUrl,
                    onValueChange = {
                        baseUrl = it
                        viewModel.updateBaseUrl(it)
                    },
                    label = { Text("API base URL") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = viewModel::saveBaseUrl,
                        modifier = Modifier.weight(1f),
                    ) { Text("Save") }
                    OutlinedButton(
                        onClick = viewModel::testConnection,
                        enabled = !viewModel.isTesting,
                        modifier = Modifier.weight(1f),
                    ) { Text(if (viewModel.isTesting) "Testing…" else "Test connection") }
                }
                viewModel.connectionMessage?.let {
                    Spacer(Modifier.height(8.dp))
                    Text(it, style = MaterialTheme.typography.labelSmall)
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "Emulator → http://10.0.2.2:8000 · physical device → your computer's LAN address.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        SectionHeader("About")
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text("CanteenPulse Student · v1.0.0", style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(6.dp))
                Text(
                    "Queue estimates combine canteen staff observations with a prediction model. " +
                        "The app never contains the model or database credentials — it only calls the API.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "This device stores your sign-in token in app-private storage only.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Spacer(Modifier.height(18.dp))
        OutlinedButton(
            onClick = {
                viewModel.logout()
                onLoggedOut()
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(if (ServiceLocator.sessionStore.isGuest) strings.exitGuest else strings.signOut)
        }
    }
}
