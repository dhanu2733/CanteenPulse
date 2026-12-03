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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.canteenpulse.student.ServiceLocator
import com.canteenpulse.student.data.remote.MenuEntryDto
import com.canteenpulse.student.ui.AppStrings
import com.canteenpulse.student.ui.UiState
import com.canteenpulse.student.ui.components.EmptyState
import com.canteenpulse.student.ui.components.ErrorState
import com.canteenpulse.student.ui.components.LoadingState
import com.canteenpulse.student.ui.viewmodel.AppViewModelFactory
import com.canteenpulse.student.ui.viewmodel.MenuViewModel

private val PERIODS = listOf("breakfast", "lunch", "snack", "dinner")

@Composable
fun MenuScreen(viewModel: MenuViewModel = viewModel(factory = AppViewModelFactory)) {
    val strings = AppStrings.forLanguage(ServiceLocator.language.value)
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(strings.menuTitle, style = MaterialTheme.typography.headlineMedium)
                Text(
                    strings.menuSubtitle,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = viewModel::refresh) {
                Icon(Icons.Filled.Refresh, contentDescription = "Refresh menu")
            }
        }

        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = viewModel.selectedPeriod == null,
                onClick = { viewModel.selectPeriod(null) },
                label = { Text("All") },
            )
            PERIODS.forEach { period ->
                FilterChip(
                    selected = viewModel.selectedPeriod == period,
                    onClick = { viewModel.selectPeriod(period) },
                    label = { Text(period.replaceFirstChar { it.uppercase() }) },
                )
            }
        }

        Spacer(Modifier.height(8.dp))
        when (val state = viewModel.state) {
            is UiState.Loading -> LoadingState("Fetching the menu…")
            is UiState.Error -> ErrorState(state.message, onRetry = viewModel::refresh)
            is UiState.Success -> {
                if (state.data.isEmpty()) {
                    EmptyState("No items published for this meal period.")
                } else {
                    LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        items(state.data, key = { "${it.foodItemId}-${it.mealPeriod}" }) { item ->
                            MenuItemCard(item)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MenuItemCard(item: MenuEntryDto) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(
            Modifier.padding(14.dp).fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(item.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(
                    item.category.replaceFirstChar { it.uppercase() } +
                        if (item.isVegetarian) " · Veg" else " · Non-veg",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (item.quantityPrepared != null) {
                    Text(
                        "Prepared today: ${item.quantityPrepared}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    item.price?.let { "₹%.0f".format(it) } ?: "—",
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
                Text(
                    if (item.isAvailable) "Available" else "Sold out",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (item.isAvailable) {
                        MaterialTheme.colorScheme.secondary
                    } else {
                        MaterialTheme.colorScheme.error
                    },
                )
            }
        }
    }
}
