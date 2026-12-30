package org.recipeworkshop.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.window.layout.FoldingFeature
import androidx.window.layout.WindowInfoTracker
import kotlinx.coroutines.flow.map

class MainActivity : ComponentActivity() {
    private val model: WorkshopViewModel by viewModels()

    override fun onStart() {
        super.onStart()
        model.refreshCatalogOnForeground()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val layout = WindowInfoTracker.getOrCreate(this).windowLayoutInfo(this).map {
            it.displayFeatures.filterIsInstance<FoldingFeature>().firstOrNull()
        }
        setContent {
            val fold by layout.collectAsStateWithLifecycle(initialValue = null)
            val state by model.state.collectAsStateWithLifecycle()
            val dark = state.screen == Screen.COOK || state.appearance == Appearance.DARK ||
                (state.appearance == Appearance.SYSTEM && isSystemInDarkTheme())
            SideEffect {
                val style = if (dark) SystemBarStyle.dark(0xff121311.toInt())
                else SystemBarStyle.light(0xfffaf9f6.toInt(), 0xfffaf9f6.toInt())
                enableEdgeToEdge(statusBarStyle = style, navigationBarStyle = style)
            }
            WorkshopTheme(state.appearance, state.screen == Screen.COOK) {
                Surface(Modifier.fillMaxSize()) {
                    WorkshopApp(model, fold)
                }
            }
        }
    }
}

@Composable
private fun WorkshopApp(model: WorkshopViewModel, fold: FoldingFeature?) {
    val state by model.state.collectAsStateWithLifecycle()
    val catalog by model.catalog.collectAsStateWithLifecycle()
    val refreshing by model.refreshing.collectAsStateWithLifecycle()
    val sending by model.sending.collectAsStateWithLifecycle()
    val message by model.message.collectAsStateWithLifecycle()
    val snacks = remember { SnackbarHostState() }
    val windowSize = LocalWindowInfo.current.containerSize
    val rail = (with(LocalDensity.current) { windowSize.width.toDp() } >= 840.dp && LocalDensity.current.fontScale < 1.4f) ||
        (fold?.orientation == FoldingFeature.Orientation.VERTICAL && fold.isSeparating)
    val home = state.screen == Screen.HOME
    BackHandler(enabled = !home || state.filterDraft != null || state.mealPickerOpen) { model.change { it.back() } }
    LaunchedEffect(message) {
        message?.let {
            snacks.showSnackbar(it)
            model.clearMessage()
        }
    }
    Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).imePadding()) {
        Row {
            if (home && rail) {
                NavigationRail(Modifier.width(88.dp)) {
                    Tab.entries.forEach { tab ->
                        NavigationRailItem(
                            selected = state.tab == tab,
                            onClick = { model.change { it.copy(tab = tab, filterDraft = null) } },
                            icon = { TabIcon(tab) }, label = { Text(tab.label()) },
                        )
                    }
                }
            }
            Scaffold(
                modifier = Modifier.weight(1f),
                contentWindowInsets = WindowInsets(0, 0, 0, 0),
                topBar = {
                    Surface {
                        Column {
                            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp)) {
                                if (!home) IconButton(onClick = { model.change { it.back() } }) {
                                    Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back")
                                }
                                Box(Modifier.weight(1f).padding(12.dp)) {
                                    Text(
                                        when (state.screen) {
                                            Screen.HOME -> state.tab.label()
                                            Screen.RECIPE -> "Recipe"
                                            Screen.COOK -> "At the counter"
                                            Screen.SUBMISSION -> if (state.reviewingDraft) "Review recipe" else "Write a recipe"
                                            Screen.SETTINGS -> "Settings"
                                        },
                                        style = MaterialTheme.typography.titleLarge,
                                    )
                                }
                                if (home) {
                                    TextButton(onClick = {
                                        model.change { it.copy(filterDraft = it.filtersFor(), mealPickerOpen = false) }
                                    }) { Text(if (state.filtersFor().active) "Filters •" else "Filters") }
                                    IconButton(onClick = { model.change { it.copy(screen = Screen.SETTINGS) } }) {
                                        Icon(Icons.Default.Settings, "Settings")
                                    }
                                } else if (state.screen == Screen.RECIPE && state.recipe != null) {
                                    TextButton(onClick = { model.toggleFavorite(state.recipe!!) }) {
                                        Text(if (state.recipe!!.id in state.favorites) "Saved ✓" else "Save")
                                    }
                                }
                            }
                            HorizontalDivider()
                        }
                    }
                },
                bottomBar = {
                    if (home && !rail) {
                        NavigationBar {
                            Tab.entries.forEach { tab ->
                                NavigationBarItem(
                                    selected = state.tab == tab,
                                    onClick = { model.change { it.copy(tab = tab, filterDraft = null) } },
                                    icon = { TabIcon(tab) }, label = { Text(tab.label()) },
                                )
                            }
                        }
                    }
                },
                snackbarHost = { SnackbarHost(snacks) },
            ) { padding ->
                Box(Modifier.fillMaxSize().padding(padding)) {
                    if (state.filterDraft != null) {
                        FilterFlow(state, catalog, fold, model::change)
                    } else when (state.screen) {
                        Screen.HOME -> HomeContent(
                            state, catalog, fold, model::change, model::toggleFavorite,
                            refresh = if (model.canRefresh) model::refreshCatalog else null, refreshing = refreshing,
                        )
                        Screen.RECIPE -> RecipeContent(state, fold, model::change)
                        Screen.COOK -> CookingContent(state, fold, model::change)
                        Screen.SUBMISSION -> SubmissionContent(
                            state, sending, model.canSend, model::updateDraft, model::sendDraft, model::newDraft, fold, model::change,
                        )
                        Screen.SETTINGS -> SafeSinglePane(fold) { SettingsContent(state, model::change) }
                    }
                    if (home && state.mealPickerOpen) MealPicker(state, model::change)
                }
            }
        }
    }
}

@Composable
private fun TabIcon(tab: Tab) {
    Icon(
        when (tab) {
            Tab.TODAY -> Icons.Default.Home
            Tab.BROWSE -> Icons.Default.Search
            Tab.SAVED -> Icons.Default.FavoriteBorder
        },
        contentDescription = null,
        modifier = Modifier.sizeIn(minWidth = 24.dp, minHeight = 24.dp),
    )
}

private fun Tab.label(): String = if (this == Tab.BROWSE) "Explore" else name.lowercase().label()
