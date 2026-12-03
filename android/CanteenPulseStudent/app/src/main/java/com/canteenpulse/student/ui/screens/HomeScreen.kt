package com.canteenpulse.student.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccessTime
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.data.remote.MenuEntryDto
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.UiState
import com.canteenpulse.student.ui.asClockTime
import com.canteenpulse.student.ui.asMinutes
import com.canteenpulse.student.ui.components.CrowdBadge
import com.canteenpulse.student.ui.components.EmptyState
import com.canteenpulse.student.ui.components.ErrorState
import com.canteenpulse.student.ui.components.LoadingState
import com.canteenpulse.student.ui.components.SectionHeader
import com.canteenpulse.student.ui.components.StatTile
import com.canteenpulse.student.ui.components.crowdColor
import com.canteenpulse.student.ui.viewmodel.AppViewModelFactory
import com.canteenpulse.student.ui.viewmodel.HomeUiModel
import com.canteenpulse.student.ui.viewmodel.HomeViewModel

@Composable
fun HomeScreen(
    onOpenQueue: () -> Unit,
    onOpenMenu: () -> Unit,
    viewModel: HomeViewModel = viewModel(factory = AppViewModelFactory),
) {
    when (val state = viewModel.state) {
        is UiState.Loading -> LoadingState()
        is UiState.Error -> Box(Modifier.fillMaxSize().padding(16.dp)) {
            ErrorState(state.message, onRetry = viewModel::refresh)
        }
        is UiState.Success -> HomeContent(
            model = state.data,
            onRefresh = viewModel::refresh,
            onOpenQueue = onOpenQueue,
            onOpenMenu = onOpenMenu,
        )
    }
}

@Composable
private fun HomeContent(
    model: HomeUiModel,
    onRefresh: () -> Unit,
    onOpenQueue: () -> Unit,
    onOpenMenu: () -> Unit,
) {
    val queue = model.queue
    val prediction = queue.prediction
    val observation = queue.observation
    val strings = AppStrings.forLanguage(ServiceLocator.language.value)

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 16.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text("CanteenPulse", style = MaterialTheme.typography.headlineMedium)
                Text(
                    "Good ${if (java.time.LocalTime.now().hour < 12) "morning" else "day"} — here is the queue right now.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = onRefresh) {
                Icon(Icons.Filled.Refresh, contentDescription = "Refresh")
            }
        }

        Spacer(Modifier.height(16.dp))

        Card(
            shape = RoundedCornerShape(24.dp),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Box(
                Modifier
                    .fillMaxWidth()
                    .background(
                        Brush.linearGradient(
                            listOf(
                                MaterialTheme.colorScheme.primary.copy(alpha = 0.14f),
                                MaterialTheme.colorScheme.secondary.copy(alpha = 0.10f),
                            )
                        )
                    )
                    .padding(20.dp)
            ) {
                Column {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(strings.estimatedWait, style = MaterialTheme.typography.labelSmall)
                        CrowdBadge(queue.crowdLevel)
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        prediction?.remainingWaitMinutes.asMinutes(),
                        style = MaterialTheme.typography.headlineLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.primary,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        if (observation != null)
                            "${observation.queueLength} people ahead · ${observation.activeCounters} counters open"
                        else "No queue observation recorded yet",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(12.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            Icons.Filled.AccessTime,
                            contentDescription = null,
                            modifier = Modifier.size(15.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.size(6.dp))
                        Text(
                            "Updated ${observation?.observedAt.asClockTime()}" +
                                if (queue.isStale) " · ${strings.staleLabel}" else " · ${strings.freshLabel}",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (queue.isStale) crowdColor("moderate") else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (prediction?.isFallback == true) {
                        Spacer(Modifier.height(6.dp))
                        Text(
                            "Estimate uses the baseline queueing formula until enough measurements exist.",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Spacer(Modifier.height(14.dp))
                    Button(onClick = onOpenQueue, modifier = Modifier.fillMaxWidth()) {
                        Text(strings.seeQueueDetails)
                    }
                }
            }
        }

        if (queue.isStale) {
            Spacer(Modifier.height(10.dp))
            Text(
                "This estimate is older than ${queue.staleAfterMinutes} minutes. Canteen staff update it manually.",
                style = MaterialTheme.typography.labelSmall,
                color = crowdColor("moderate"),
            )
        }

        SectionHeader(strings.bestTimeToVisit, "Quietest upcoming windows from recent observations")
        if (model.windows.isEmpty()) {
            EmptyState("No visiting windows yet — they appear once queue observations are recorded.")
        } else {
            val best = model.windows.first()
            Card(
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(16.dp)) {
                    Text(
                        "${best.dayLabel.replaceFirstChar { it.uppercase() }} at ${best.timeLabel}",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        "Expected ${best.expectedWaitMinutes.asMinutes()} wait · ${best.crowdLevel} crowd " +
                            "· based on ${best.samples} observations" +
                            if (!best.reliable) " (low sample)" else "",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }

        SectionHeader(strings.todaysMenu, "Meal period: ${model.menu.firstOrNull()?.mealPeriod ?: "—"}")
        if (model.menu.isEmpty()) {
            EmptyState("The menu has not been published for this meal period.")
        } else {
            model.menu.filter { it.isAvailable }.take(4).forEach { item ->
                MenuRow(item)
            }
            TextButton(onClick = onOpenMenu) { Text(strings.viewFullMenu) }
        }

        Spacer(Modifier.height(18.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            StatTile(
                label = "Counters open",
                value = observation?.activeCounters?.toString() ?: "—",
                hint = "Staff available: ${observation?.availableStaff ?: "—"}",
                modifier = Modifier.weight(1f),
            )
            StatTile(
                label = "Service speed",
                value = observation?.avgServiceTimeSec?.let { "%.0f s".format(it) } ?: "—",
                hint = "Recent average per order",
                modifier = Modifier.weight(1f),
                accent = MaterialTheme.colorScheme.secondary,
            )
        }

        Spacer(Modifier.height(16.dp))
        Text(
            queue.sourceNotice,
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun MenuRow(item: MenuEntryDto) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Row(
            Modifier.padding(14.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(item.name, style = MaterialTheme.typography.titleMedium)
                Text(
                    item.category.replaceFirstChar { it.uppercase() } +
                        if (item.isVegetarian) " · Veg" else " · Non-veg",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(
                item.price?.let { "₹%.0f".format(it) } ?: "—",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary,
            )
        }
    }
}
