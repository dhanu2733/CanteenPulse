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
import androidx.compose.material3.FilterChip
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
import com.canteenpulse.student.ui.asMinutes
import com.canteenpulse.student.ui.components.EmptyState
import com.canteenpulse.student.ui.components.ErrorState
import com.canteenpulse.student.ui.components.LoadingState
import com.canteenpulse.student.ui.components.SectionHeader
import com.canteenpulse.student.ui.components.SimpleBarChart
import com.canteenpulse.student.ui.components.StatTile
import com.canteenpulse.student.ui.viewmodel.AnalyticsViewModel
import com.canteenpulse.student.ui.viewmodel.AppViewModelFactory

@Composable
fun AnalyticsScreen(viewModel: AnalyticsViewModel = viewModel(factory = AppViewModelFactory)) {
    when (val state = viewModel.state) {
        is UiState.Loading -> LoadingState("Crunching the last few days…")
        is UiState.Error -> Box(Modifier.fillMaxSize().padding(16.dp)) {
            ErrorState(state.message, onRetry = viewModel::refresh)
        }
        is UiState.Success -> {
            val model = state.data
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
                        Text(strings.trendsTitle, style = MaterialTheme.typography.headlineMedium)
                        Text(
                            strings.trendsSubtitle,
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    IconButton(onClick = viewModel::refresh) {
                        Icon(Icons.Filled.Refresh, contentDescription = "Refresh analytics")
                    }
                }

                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(7, 14, 30).forEach { days ->
                        FilterChip(
                            selected = viewModel.windowDays == days,
                            onClick = { viewModel.selectWindow(days) },
                            label = { Text("$days days") },
                        )
                    }
                }

                if (stats.n > 0) {
                    Spacer(Modifier.height(14.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        StatTile("Average wait", stats.mean.asMinutes(), modifier = Modifier.weight(1f))
                        StatTile("Median", stats.median.asMinutes(), modifier = Modifier.weight(1f))
                        StatTile("Longest typical", stats.p90.asMinutes(), modifier = Modifier.weight(1f))
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "${stats.n} customers measured · ${model.stats.definition}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }

                SectionHeader("Average queue length", "Hourly means over the selected window")
                if (model.history.hourly.isEmpty()) {
                    EmptyState("No observations in this window.")
                } else {
                    Card(
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(16.dp)) {
                            SimpleBarChart(
                                values = model.history.hourly.takeLast(14).map {
                                    "%02d".format(it.hour) to it.avgQueueLength.toFloat()
                                }
                            )
                        }
                    }
                }

                SectionHeader("Waiting time by meal period")
                if (model.stats.byMealPeriod.isEmpty()) {
                    EmptyState("No waiting-time records yet.")
                } else {
                    model.stats.byMealPeriod.forEach { period ->
                        Card(
                            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 3.dp),
                        ) {
                            Row(
                                Modifier.padding(14.dp).fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    period.mealPeriod.replaceFirstChar { it.uppercase() },
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Text(
                                    "${period.meanWaitMinutes.asMinutes()} · ${period.n} customers",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }

                Spacer(Modifier.height(14.dp))
                Text(
                    "These are historical waiting times recorded from arrival to service start — they are " +
                        "not a live estimate.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
