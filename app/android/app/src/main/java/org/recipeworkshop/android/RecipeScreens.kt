package org.recipeworkshop.android

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.window.layout.FoldingFeature

@Composable
fun RecipeContent(state: AppState, fold: FoldingFeature?, change: ChangeState) {
    val recipe = state.recipe ?: return MissingRecipe(change)
    val header: @Composable () -> Unit = {
        RecipePhoto(recipe)
        Text(recipe.title, style = MaterialTheme.typography.headlineLarge, modifier = Modifier.semantics { heading() })
        Text(recipe.metadata())
        recipe.summary?.takeIf(String::isNotBlank)?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
        RecipeCredit(recipe)
        if (recipe.diets.isNotEmpty()) Text(recipe.diets.joinToString(" · ") { it.label() })
        if (state.viewingCookingRecipe && state.cookingFinished) Text("Cooking finished. Enjoy your meal.", style = MaterialTheme.typography.titleMedium)
        if (recipe.steps.isNotEmpty()) {
            Button(onClick = { change { it.requestCooking() } }) {
                Text(
                    if (state.viewingCookingRecipe && state.cookingFinished) "Cook again"
                    else if (state.viewingCookingRecipe && state.cookingStarted) "Continue cooking"
                    else "Start cooking",
                )
            }
        } else Text("Guided cooking needs a method. No steps have been provided.")
    }
    val ingredients: @Composable () -> Unit = {
        Text("Ingredients", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.semantics { heading() })
        if (recipe.ingredients.isEmpty()) Text("No ingredient list has been provided.")
        recipe.ingredients.forEachIndexed { index, ingredient ->
            CheckRow(ingredient, index in state.recipeChecks) {
                change { it.toggleRecipeIngredient(index) }
            }
        }
    }
    val method: @Composable () -> Unit = {
        Text("Method", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.semantics { heading() })
        if (recipe.steps.isEmpty()) Text("No method has been provided.")
        recipe.steps.forEachIndexed { index, step ->
            Text("${index + 1}. $step", style = MaterialTheme.typography.bodyLarge)
        }
    }
    AdaptivePanes(
        fold,
        first = {
            RecipeColumn(state, "recipe-${recipe.id}-ingredients", change) {
                header()
                HorizontalDivider()
                ingredients()
            }
        },
        second = { RecipeColumn(state, "recipe-${recipe.id}-method", change, method) },
        compact = {
            RecipeColumn(state, "recipe-${recipe.id}-all", change) {
                header()
                HorizontalDivider()
                ingredients()
                HorizontalDivider()
                method()
            }
        },
    )
    state.pendingCookingRecipe?.let { pending ->
        AlertDialog(
            onDismissRequest = { change { it.copy(pendingCookingRecipe = null) } },
            title = { Text("Replace current cooking session?") },
            text = {
                Text("You’re cooking ${state.activeCookingRecipe?.title.orEmpty()}. Starting ${pending.title} will replace its step and ingredient checks.")
            },
            confirmButton = {
                TextButton(onClick = { change { it.confirmCookingReplacement() } }) { Text("Replace and start") }
            },
            dismissButton = {
                TextButton(onClick = { change { it.copy(pendingCookingRecipe = null) } }) { Text("Keep current session") }
            },
        )
    }
}

@Composable
private fun RecipeColumn(state: AppState, key: String, change: ChangeState, content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(savedScroll(state, key, change)).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) { content() }
}

@Composable
fun CookingContent(state: AppState, fold: FoldingFeature?, change: ChangeState) {
    val recipe = state.sessionRecipe ?: return MissingRecipe(change)
    if (recipe.steps.isEmpty()) return MissingRecipe(change)
    val step = state.cookStep.coerceIn(0, recipe.steps.lastIndex)
    val instructionBody: @Composable (Boolean) -> Unit = { showFallback ->
        Text(recipe.title, style = MaterialTheme.typography.titleMedium)
        Text("STEP ${step + 1} OF ${recipe.steps.size}", style = MaterialTheme.typography.labelLarge)
        LinearProgressIndicator(progress = { (step + 1).toFloat() / recipe.steps.size }, modifier = Modifier.fillMaxWidth())
        Text(
            recipe.steps[step], style = MaterialTheme.typography.headlineLarge.let {
                if (state.largerInstructions) it.copy(fontSize = 40.sp, lineHeight = 48.sp) else it
            },
            modifier = Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite },
        )
        if (showFallback || recipe.stepIngredients != null) ChecklistRows(state, recipe, change, stepOnly = true)
        recipe.steps.getOrNull(step + 1)?.let {
            HorizontalDivider()
            Text("NEXT", style = MaterialTheme.typography.labelLarge)
            Text(it, style = MaterialTheme.typography.bodyLarge)
        }
    }
    val instruction: @Composable (Boolean) -> Unit = { showFallback ->
        Column(
            Modifier.fillMaxSize().verticalScroll(savedScroll(state, "cook-${recipe.id}-$step", change)).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(20.dp),
        ) { instructionBody(showFallback) }
    }
    val ingredients: @Composable () -> Unit = {
        IngredientChecklist(state, recipe, change)
    }
    val controls: @Composable () -> Unit = {
        CookingButtons(step, recipe.steps.size, change)
    }
    TabletopOr(
        fold, step = { instruction(false) },
        controls = {
            Column(Modifier.fillMaxSize()) {
                Box(Modifier.weight(1f)) { ingredients() }
                controls()
            }
        },
        fallback = {
            AdaptivePanes(
                fold,
                first = ingredients,
                second = {
                    Column(Modifier.fillMaxSize()) {
                        Box(Modifier.weight(1f)) { instruction(false) }
                        controls()
                    }
                },
                compact = {
                    BoxWithConstraints(Modifier.fillMaxSize()) {
                        if (maxHeight < 400.dp || LocalDensity.current.fontScale > 1.35f) {
                            Column(
                                Modifier.fillMaxSize().verticalScroll(savedScroll(state, "cook-${recipe.id}-accessible-$step", change)).padding(20.dp),
                                verticalArrangement = Arrangement.spacedBy(16.dp),
                            ) {
                                instructionBody(true)
                                IngredientToggle(state, recipe, change)
                                if (state.showIngredients) ChecklistRows(state, recipe, change)
                                controls()
                            }
                        } else Column(Modifier.fillMaxSize()) {
                            if (state.showIngredients) Box(Modifier.weight(1f)) { ingredients() }
                            else Box(Modifier.weight(1f)) { instruction(true) }
                            IngredientToggle(state, recipe, change)
                            controls()
                        }
                    }
                },
            )
        },
    )
}

@Composable
private fun IngredientChecklist(state: AppState, recipe: Recipe, change: ChangeState) {
    Column(
        Modifier.fillMaxSize().verticalScroll(savedScroll(state, "cook-${recipe.id}-ingredients", change)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        ChecklistRows(state, recipe, change)
    }
}

@Composable
private fun ChecklistRows(state: AppState, recipe: Recipe, change: ChangeState, stepOnly: Boolean = false) {
    val links = recipe.stepIngredients?.getOrNull(state.cookStep)
    Text(if (stepOnly && links != null) "For this step" else "Ingredients", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.semantics { heading() })
    if (!stepOnly) {
        Text("${state.checked.size} of ${recipe.ingredients.size} checked")
        if (links != null) Text("Highlighted ingredients are linked to this step.", style = MaterialTheme.typography.bodySmall)
    } else if (links == null) Text("Full list · no step links provided", style = MaterialTheme.typography.bodySmall)
    else if (links.isEmpty()) Text("No ingredients linked to this step.")
    if (recipe.ingredients.isEmpty()) Text("No ingredient list has been provided.")
    recipe.ingredients.forEachIndexed { index, ingredient ->
        if (!stepOnly || links == null || index in links) {
            CheckRow(ingredient, index in state.checked, highlighted = !stepOnly && links?.contains(index) == true) {
                change { it.copy(checked = if (index in it.checked) it.checked - index else it.checked + index) }
            }
        }
    }
}

@Composable
private fun IngredientToggle(state: AppState, recipe: Recipe, change: ChangeState) {
    TextButton(
        onClick = { change { it.copy(showIngredients = !it.showIngredients) } },
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
    ) { Text(if (state.showIngredients) "Return to current step" else "Show ingredients (${state.checked.size}/${recipe.ingredients.size})") }
}

@Composable
private fun CookingButtons(step: Int, total: Int, change: ChangeState) {
    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { change { it.nextStep() } }, modifier = Modifier.fillMaxWidth()) {
            Text(if (step == total - 1) "Finish cooking" else "Next step")
        }
        OutlinedButton(
            onClick = { change { it.copy(cookStep = (it.cookStep - 1).coerceAtLeast(0)) } },
            enabled = step > 0, modifier = Modifier.fillMaxWidth(),
        ) { Text("Previous step") }
    }
}

@Composable
private fun MissingRecipe(change: ChangeState) {
    Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text("This recipe is unavailable.", style = MaterialTheme.typography.headlineSmall)
        Button(onClick = { change { it.copy(screen = Screen.HOME) } }) { Text("Back to recipes") }
    }
}
