package org.recipeworkshop.android

import androidx.compose.foundation.Image
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.window.layout.FoldingFeature
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import java.time.LocalTime

typealias ChangeState = ((AppState) -> AppState) -> Unit

@OptIn(FlowPreview::class)
@Composable
fun savedScroll(state: AppState, key: String, change: ChangeState): ScrollState {
    val scroll = remember(key) { ScrollState(state.scrolls[key] ?: 0) }
    val latestChange by rememberUpdatedState(change)
    LaunchedEffect(scroll, key) {
        snapshotFlow { scroll.value }.distinctUntilChanged().debounce(250).collect { value ->
            latestChange { it.copy(scrolls = it.scrolls + (key to value)) }
        }
    }
    DisposableEffect(scroll, key) {
        onDispose { latestChange { it.copy(scrolls = it.scrolls + (key to scroll.value)) } }
    }
    return scroll
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HomeContent(
    state: AppState,
    catalog: Catalog,
    fold: FoldingFeature?,
    change: ChangeState,
    favorite: (Recipe) -> Unit,
    refresh: (() -> Unit)? = null,
    refreshing: Boolean = false,
) {
    if (state.tab == Tab.TODAY) return TodayContent(state, catalog, fold, change, favorite)
    val saved = state.tab == Tab.SAVED
    val filters = state.filtersFor()
    val recipes = catalog.recipes.filter {
        filters.matches(it) && (!saved || it.id in state.favorites) &&
            (state.query().isBlank() || (listOf(it.title) + it.ingredients).any { text ->
                text.contains(state.query().trim(), ignoreCase = true)
            })
    }
    val header: @Composable () -> Unit = {
        Text(if (saved) "Your kitchen shelf" else "The kitchen index", style = MaterialTheme.typography.headlineLarge)
        if (!saved) {
            Text(
                if (BuildConfig.DEMO_CATALOG) "Local demo · synthetic recipes" else "Available offline · on this device",
                style = MaterialTheme.typography.bodySmall,
            )
            if (refresh != null) OutlinedButton(onClick = refresh, enabled = !refreshing) {
                Text(if (refreshing) "Checking catalog…" else "Refresh catalog")
            }
        }
        if (saved) ResumeCookingCard(state, change)
        if (saved && state.hasDraft) {
            TextButton(onClick = { change { it.copy(screen = Screen.SUBMISSION) } }) {
                Text("${state.draft.title.ifBlank { "Untitled recipe" }} · Draft")
            }
        }
        OutlinedTextField(
            state.query(), onValueChange = { query -> change { it.withQuery(query) } },
            label = { Text("Search recipes or ingredients") }, modifier = Modifier.fillMaxWidth(), singleLine = true,
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("", "breakfast", "lunch", "dinner").forEach { meal ->
                FilterChip(
                    selected = filters.meal == meal,
                    onClick = { change { it.withFilters(it.filtersFor().copy(meal = meal)) } },
                    label = { Text(meal.label().ifEmpty { "All meals" }) },
                )
            }
        }
        if (filters.active) Text("Filters applied", style = MaterialTheme.typography.labelLarge)
        catalog.notice?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    }
    val list: @Composable (List<Recipe>, String, Boolean) -> Unit = { items, key, withHeader ->
        Column(
            Modifier.fillMaxSize().verticalScroll(savedScroll(state, key, change)).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            if (withHeader) header()
            if (recipes.isEmpty()) {
                Text(
                    when {
                        catalog.recipes.isEmpty() -> "Your cookbook starts here."
                        saved && state.favorites.isEmpty() -> "Keep a favorite."
                        else -> "No matching recipes."
                    },
                    style = MaterialTheme.typography.headlineMedium,
                )
                Text(
                    if (catalog.recipes.isEmpty()) "There aren’t any approved recipes in this collection yet. Start a private draft on this device."
                    else if (saved && state.favorites.isEmpty()) "Save a recipe and it will be here whenever you need it."
                    else "Try another search or clear this section’s filters. Your other sections won’t change.",
                )
                OutlinedButton(onClick = { change { it.withFilters(Filters()).withQuery("") } }) { Text("Clear search and filters") }
            } else {
                val sections = when {
                    saved -> listOf("" to items)
                    key == "browse-all" -> listOf(
                        "Dishes" to items.filter { it.role != "pantry" },
                        "Pantry essentials" to items.filter { it.role == "pantry" },
                    )
                    else -> listOf((if (key == "browse-pantry") "Pantry essentials" else "Dishes") to items)
                }
                sections.forEach { (heading, section) ->
                    if (section.isNotEmpty() && heading.isNotBlank()) Text(heading, style = MaterialTheme.typography.headlineSmall)
                    section.forEach { recipe ->
                        RecipeCard(recipe, recipe.id in state.favorites, { change { it.open(recipe) } }, { favorite(recipe) })
                    }
                }
                if (items.isEmpty()) Text("No recipes in this section.")
            }
            if (withHeader) DraftAction(state, change)
        }
    }
    if (saved || recipes.isEmpty()) SafeSinglePane(fold) {
        list(recipes, if (saved) "saved" else "browse-empty", true)
    } else AdaptivePanes(
        fold,
        first = { list(recipes.filter { it.role != "pantry" }, "browse-dishes", true) },
        second = { list(recipes.filter { it.role == "pantry" }, "browse-pantry", false) },
        compact = { list(recipes, "browse-all", true) },
    )
}

@Composable
private fun TodayContent(state: AppState, catalog: Catalog, fold: FoldingFeature?, change: ChangeState, favorite: (Recipe) -> Unit) {
    val meal = state.currentMeal(LocalTime.now().hour)
    val choices = catalog.todayRecipes(meal, state.filters)
    val matches = choices.meal
    val recipe = matches.firstOrNull()
    val lead: @Composable () -> Unit = {
        Column(
            Modifier.fillMaxSize().verticalScroll(savedScroll(state, "today-lead", change)).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            ResumeCookingCard(state, change)
            Text(
                if (state.mealSelection.isEmpty() && state.filters.meal.isEmpty()) "BY YOUR LOCAL TIME" else "COOKING FOR",
                style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary,
            )
            TextButton(onClick = { change { it.copy(mealPickerOpen = true) } }) {
                Text("${meal.label()} ▾", style = MaterialTheme.typography.displaySmall)
            }
            if (BuildConfig.DEMO_CATALOG) Text("Local demo · synthetic recipes", style = MaterialTheme.typography.labelLarge)
            if (recipe != null) {
                RecipeCard(recipe, recipe.id in state.favorites, { change { it.open(recipe) } }, { favorite(recipe) }, lead = true)
                if (matches.size > 1) {
                    Text("More for ${meal.lowercase()}", style = MaterialTheme.typography.headlineSmall)
                    matches.drop(1).forEach {
                        RecipeCard(it, it.id in state.favorites, { change { current -> current.open(it) } }, { favorite(it) })
                    }
                }
            } else {
                Text(
                    if (catalog.recipes.isEmpty()) "Your cookbook starts here." else "No recipes for ${meal.lowercase()}.",
                    style = MaterialTheme.typography.headlineLarge,
                )
                Text(
                    if (catalog.recipes.isEmpty()) "There aren’t any approved recipes in this collection yet. Start a draft and keep it on this device."
                    else "Other dishes and pantry below respect your time and dietary choices. They are not ${meal.lowercase()} suggestions.",
                )
                if (choices.otherDishes.isNotEmpty()) {
                    Text("Other dishes · not ${meal.lowercase()}", style = MaterialTheme.typography.headlineSmall)
                    choices.otherDishes.forEach { other ->
                        RecipeCard(other, other.id in state.favorites, { change { it.open(other) } }, { favorite(other) })
                    }
                }
                if (choices.pantry.isNotEmpty()) {
                    Text("From the pantry · staples, not meal suggestions", style = MaterialTheme.typography.headlineSmall)
                    choices.pantry.forEach { staple ->
                        RecipeCard(staple, staple.id in state.favorites, { change { it.open(staple) } }, { favorite(staple) })
                    }
                }
                if (catalog.recipes.isNotEmpty() && choices.otherDishes.isEmpty() && choices.pantry.isEmpty()) {
                    Text("No other dishes or pantry staples match these time and dietary choices.")
                }
                if (catalog.recipes.isNotEmpty()) Button(onClick = { change { it.copy(tab = Tab.BROWSE) } }) { Text("Explore recipes") }
            }
            DraftAction(state, change)
            catalog.notice?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        }
    }
    AdaptivePanes(
        fold, first = lead,
        second = {
            Column(
                Modifier.fillMaxSize().verticalScroll(savedScroll(state, "today-preview", change)).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(if (recipe == null) "A kitchen of your own" else "A few things you’ll need", style = MaterialTheme.typography.headlineMedium)
                if (recipe == null) Text("Explore the local collection, save favorites, or keep a recipe draft. No account needed.")
                else {
                    recipe.ingredients.take(5).forEach { Text("• $it", style = MaterialTheme.typography.bodyLarge) }
                    if (recipe.ingredients.isEmpty()) Text("No ingredient list has been provided.")
                    OutlinedButton(onClick = { change { it.open(recipe) } }) { Text("Open recipe") }
                }
            }
        },
        compact = lead,
    )
}

@Composable
private fun ResumeCookingCard(state: AppState, change: ChangeState) {
    val active = state.activeCookingRecipe ?: return
    Card(onClick = { change { it.resumeCooking() } }, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Resume cooking", color = MaterialTheme.colorScheme.primary)
            Text(active.title, style = MaterialTheme.typography.headlineSmall)
            Text("Step ${state.cookStep.coerceIn(0, active.steps.lastIndex) + 1} of ${active.steps.size}")
        }
    }
}

@Composable
private fun DraftAction(state: AppState, change: ChangeState) {
    TextButton(onClick = { change { it.copy(screen = Screen.SUBMISSION) } }) {
        Text(if (state.hasDraft) "Continue your draft" else "Write a recipe")
    }
}

/** Only explicitly named local drawables; missing resources leave an editorial layout, never a remote image. */
@Composable
fun RecipePhoto(recipe: Recipe) {
    val context = LocalContext.current
    val id = remember(recipe.photo, context) {
        recipe.photo?.takeIf(localPhotoName::matches)?.let {
            context.resources.getIdentifier(it, "drawable", context.packageName)
        } ?: 0
    }
    if (id != 0) Image(
        painterResource(id), contentDescription = null, contentScale = ContentScale.Crop,
        modifier = Modifier.fillMaxWidth().height(200.dp),
    )
}

@Composable
private fun RecipeCard(recipe: Recipe, saved: Boolean, open: () -> Unit, favorite: (() -> Unit)?, lead: Boolean = false) {
    Card(
        onClick = open, modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
    ) {
        RecipePhoto(recipe)
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(recipe.role.label().ifBlank { "Recipe" }.uppercase(), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            Text(
                recipe.title, style = if (lead) MaterialTheme.typography.headlineLarge else MaterialTheme.typography.headlineSmall,
                modifier = Modifier.semantics { heading() },
            )
            Text(recipe.metadata(), style = MaterialTheme.typography.bodyMedium)
            recipe.summary?.takeIf(String::isNotBlank)?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
            RecipeCredit(recipe)
            if (recipe.diets.isNotEmpty()) Text(recipe.diets.joinToString(" · ") { it.label() }, style = MaterialTheme.typography.bodySmall)
            Button(onClick = open) { Text("View recipe") }
            if (favorite != null) TextButton(onClick = favorite) { Text(if (saved) "Saved ✓" else "Save recipe") }
        }
    }
}

@Composable
fun RecipeCredit(recipe: Recipe) {
    recipe.credit?.trim()?.takeIf(String::isNotEmpty)?.let {
        Text("Credit: $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

fun Recipe.metadata(): String = listOfNotNull(
    minutes.takeIf { it > 0 }?.let { "$it min" },
    servings.takeIf(String::isNotBlank),
).joinToString(" · ").ifBlank { "Timing and yield not provided" }

@Composable
fun MealPicker(state: AppState, change: ChangeState) {
    AlertDialog(
        onDismissRequest = { change { it.copy(mealPickerOpen = false) } },
        title = { Text("Choose a meal") },
        text = {
            Column {
                listOf("", "breakfast", "lunch", "dinner").forEach { meal ->
                    TextButton(
                        onClick = {
                            change { it.copy(mealSelection = meal, filters = it.filters.copy(meal = ""), mealPickerOpen = false) }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            (if (meal.isEmpty()) "Automatic · ${mealAt(LocalTime.now().hour).label()}" else meal.label()) +
                                if (meal == state.mealSelection.ifEmpty { state.filters.meal }) " ✓" else "",
                        )
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { change { it.copy(mealPickerOpen = false) } }) { Text("Close") } },
    )
}

@Composable
fun FilterFlow(state: AppState, catalog: Catalog, fold: FoldingFeature?, change: ChangeState) {
    AdaptivePanes(
        fold,
        first = { HomeContent(state.copy(filterDraft = null), catalog, null, change, { recipe ->
            change { it.copy(favorites = if (recipe.id in it.favorites) it.favorites - recipe.id else it.favorites + recipe.id) }
        }) },
        second = { FilterEditor(state, catalog, change) },
        compact = { FilterEditor(state, catalog, change) },
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FilterEditor(state: AppState, catalog: Catalog, change: ChangeState) {
    val draft = state.filterDraft ?: return
    fun edit(transform: (Filters) -> Filters) = change { it.copy(filterDraft = transform(it.filterDraft ?: it.filtersFor())) }
    Column(
        Modifier.fillMaxSize().verticalScroll(savedScroll(state, "filters", change)).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Time & diet", style = MaterialTheme.typography.headlineMedium, modifier = Modifier.weight(1f))
            TextButton(onClick = { change { it.copy(filterDraft = null) } }) { Text("Close") }
        }
        Text("Changes stay here until you apply them. Meal selection is separate.")
        Text("Total time", style = MaterialTheme.typography.titleMedium)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(null, 15, 30, 45, 60).forEach { minutes ->
                FilterChip(selected = draft.maxMinutes == minutes, onClick = { edit { it.copy(maxMinutes = minutes) } }, label = { Text(minutes?.let { "$it min or less" } ?: "Any time") })
            }
        }
        Text("Dietary preferences", style = MaterialTheme.typography.titleMedium)
        val diets = (catalog.recipes.flatMap { it.diets } + listOf("vegan", "vegetarian", "dairy-free", "gluten-free")).distinct().sorted()
        diets.forEach { diet ->
            CheckRow(diet.label(), diet in draft.diets) {
                edit { it.copy(diets = if (diet in it.diets) it.diets - diet else it.diets + diet) }
            }
        }
        Text("All recipes are vegetarian. Other dietary matches require supplied labels, not guesses. Labels are not an allergy guarantee.", style = MaterialTheme.typography.bodySmall)
        HorizontalDivider()
        val count = catalog.recipes.count {
            draft.matches(it) && (state.tab != Tab.TODAY || state.currentMeal(LocalTime.now().hour) in it.meals) &&
                (state.tab != Tab.SAVED || it.id in state.favorites) &&
                (state.tab == Tab.TODAY || state.query().isBlank() || (listOf(it.title) + it.ingredients).any { text ->
                    text.contains(state.query().trim(), ignoreCase = true)
                })
        }
        Text("$count ${if (count == 1) "recipe matches" else "recipes match"}", style = MaterialTheme.typography.titleMedium)
        if (state.tab == Tab.TODAY && count == 0) {
            val fallback = catalog.todayRecipes(state.currentMeal(LocalTime.now().hour), draft)
            Text("${fallback.otherDishes.size + fallback.pantry.size} other dishes and pantry staples match time and diet.")
        }
        Button(onClick = { change { it.withFilters(draft).copy(filterDraft = null) } }, modifier = Modifier.fillMaxWidth()) { Text("Apply filters") }
        OutlinedButton(
            onClick = { edit { Filters(meal = it.meal, role = it.role) } }, modifier = Modifier.fillMaxWidth(),
        ) { Text("Reset time and diet") }
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
fun CheckRow(label: String, checked: Boolean, enabled: Boolean = true, highlighted: Boolean = false, onChange: () -> Unit) {
    androidx.compose.material3.Surface(
        color = if (highlighted) MaterialTheme.colorScheme.primaryContainer else androidx.compose.ui.graphics.Color.Transparent,
    ) {
        Row(
            Modifier.fillMaxWidth().toggleable(checked, enabled = enabled, role = Role.Checkbox, onValueChange = { onChange() })
                .semantics { if (highlighted) stateDescription = "For this step" }.padding(vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(checked, onCheckedChange = null, enabled = enabled, modifier = Modifier.padding(12.dp))
            Text(label, modifier = Modifier.weight(1f).padding(end = 12.dp), style = MaterialTheme.typography.bodyLarge)
        }
    }
}
