package com.canteenpulse.student.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.UiState
import com.canteenpulse.student.ui.asClockTime
import com.canteenpulse.student.ui.asMinutes
import com.canteenpulse.student.ui.components.CrowdBadge
import com.canteenpulse.student.ui.components.EmptyState
import com.canteenpulse.student.ui.components.ErrorState
import com.canteenpulse.student.ui.components.LoadingState
import com.canteenpulse.student.ui.components.SectionHeader
import com.canteenpulse.student.ui.components.SimpleBarChart
import com.canteenpulse.student.ui.components.StatTile
import com.canteenpulse.student.ui.components.crowdColor
import com.canteenpulse.student.ui.viewmodel.AppViewModelFactory
import com.canteenpulse.student.ui.viewmodel.QueueUiModel
import com.canteenpulse.student.ui.viewmodel.QueueViewModel

@Composable
fun QueueScreen(viewModel: QueueViewModel = viewModel(factory = AppViewModelFactory)) {
    when (val state = viewModel.state) {
        is UiState.Loading -> LoadingState("Reading the latest queue conditions…")
        is UiState.Error -> Box(Modifier.fillMaxSize().padding(16.dp)) {
            ErrorState(state.message, onRetry = viewModel::refresh)
        }
        is UiState.Success -> QueueContent(state.data, viewModel::refresh)
    }
}

@Composable
private fun QueueContent(model: QueueUiModel, onRefresh: () -> Unit) {
    val queue = model.queue
    val observation = queue.observation
    val prediction = queue.prediction
    val stats = model.stats.waitingTime
    val strings = AppStrings.forLanguage(ServiceLocator.language.value)

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(strings.queueTitle, style = MaterialTheme.typography.headlineMedium)
                Text(
                    strings.queueSubtitle,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = onRefresh) {
                Icon(Icons.Filled.Refresh, contentDescription = "Refresh")
            }
        }

        Spacer(Modifier.height(14.dp))
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(18.dp)) {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("Right now", style = MaterialTheme.typography.titleMedium)
                    CrowdBadge(queue.crowdLevel)
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    prediction?.remainingWaitMinutes.asMinutes(),
                    style = MaterialTheme.typography.headlineLarge,
                    color = crowdColor(queue.crowdLevel),
                )
                Text(
                    if (observation != null)
                        "${observation.queueLength} people waiting · ${observation.mealPeriod.replaceFirstChar { it.uppercase() }}" +
                            " · updated ${observation.observedAt.asClockTime()}"
                    else "No observation recorded yet",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (prediction != null) {
                    Spacer(Modifier.height(10.dp))
                    Text(
                        "Likely range ${prediction.confidenceLowerSeconds / 60}–${prediction.confidenceUpperSeconds / 60} min " +
                            "· model ${prediction.modelName}${if (prediction.isFallback) " (baseline)" else ""}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        "Crowd rule: ${queue.labelRule}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }

        SectionHeader("Less-crowded windows")
        if (model.windows.isEmpty()) {
            EmptyState("No windows available yet.")
        } else {
            model.windows.forEach { window ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 3.dp),
                ) {
                    Row(
                        Modifier.padding(14.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column {
                            Text(
                                "${window.dayLabel.replaceFirstChar { it.uppercase() }} · ${window.timeLabel}",
                                style = MaterialTheme.typography.titleMedium,
                            )
                            Text(
                                "${window.expectedWaitMinutes.asMinutes()} expected · ${window.expectedQueueLength.toInt()} people",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        CrowdBadge(window.crowdLevel)
                    }
                }
            }
            Text(
                "Windows are averaged from recorded conditions, not a guarantee.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 6.dp),
            )
        }

        SectionHeader("Queue length by hour", "Last 7 days of observations")
        if (model.history.hourly.isEmpty()) {
            EmptyState("No observations recorded in the last week.")
        } else {
            val points = model.history.hourly.takeLast(12).map {
                "%02d:00".format(it.hour) to it.avgQueueLength.toFloat()
            }
            Card(
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(16.dp)) {
                    SimpleBarChart(values = points)
                }
            }
        }

        SectionHeader("Historical waiting time", "Total wait from arrival to service start")
        if (stats.n > 0) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                StatTile("Mean", stats.mean.asMinutes(), modifier = Modifier.weight(1f))
                StatTile("Median", stats.median.asMinutes(), modifier = Modifier.weight(1f))
                StatTile(
                    "90th percentile",
                    stats.p90.asMinutes(),
                    modifier = Modifier.weight(1f),
                    accent = MaterialTheme.colorScheme.tertiary,
                )
            }
            Spacer(Modifier.height(8.dp))
            Text(
                "Based on ${stats.n} recorded customers · ${model.stats.definition}",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            EmptyState("No service timings recorded yet.")
        }
    }
}
