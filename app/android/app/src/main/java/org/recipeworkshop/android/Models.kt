package org.recipeworkshop.android

import kotlinx.serialization.Serializable
import kotlinx.serialization.KSerializer
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.util.UUID

internal val localJson = Json { ignoreUnknownKeys = true; encodeDefaults = true }

@Serializable
data class Recipe(
    val id: String,
    val title: String,
    val role: String = "",
    val meals: List<String> = emptyList(),
    val minutes: Int = 0,
    @Serializable(with = ServingsSerializer::class)
    val servings: String = "",
    val ingredients: List<String> = emptyList(),
    val steps: List<String> = emptyList(),
    val diets: List<String> = emptyList(),
    val photo: String? = null,
    val stepIngredients: List<List<Int>>? = null,
    val summary: String? = null,
    val credit: String? = null,
)

data class Catalog(
    val recipes: List<Recipe>,
    val notice: String? = null,
    val revision: Int = 0,
    val valid: Boolean = true,
) {
    companion object {
        fun read(raw: String): Catalog = runCatching {
            val root = localJson.parseToJsonElement(raw).jsonObject
            require(root["version"]?.jsonPrimitive?.let { !it.isString && it.intOrNull == 1 } == true)
            require(root["revision"]?.jsonPrimitive?.let { !it.isString && (it.intOrNull ?: 0) > 0 } == true)
            val entries = root.getValue("recipes").jsonArray
            val stringFields = setOf("id", "title", "role")
            val arrayFields = setOf("meals", "ingredients", "steps", "diets")
            entries.forEach { entry ->
                val fields = entry.jsonObject
                require(fields.keys.containsAll(stringFields + arrayFields + setOf("minutes", "servings")))
                require(stringFields.all { fields.getValue(it).jsonPrimitive.isString })
                require(arrayFields.all { field -> fields.getValue(field).jsonArray.all { it.jsonPrimitive.isString } })
                require(fields.getValue("minutes").jsonPrimitive.let { !it.isString && (it.intOrNull ?: -1) >= 0 })
                fields["photo"]?.takeUnless { it is JsonNull }?.let {
                    require(it.jsonPrimitive.isString && localPhotoName.matches(it.jsonPrimitive.content))
                }
                fields["summary"]?.takeUnless { it is JsonNull }?.let { require(it.jsonPrimitive.isString) }
                fields["credit"]?.takeUnless { it is JsonNull }?.let { require(it.jsonPrimitive.isString) }
                fields["stepIngredients"]?.takeUnless { it is JsonNull }?.let { links ->
                    require(links.jsonArray.size == fields.getValue("steps").jsonArray.size)
                    val ingredientCount = fields.getValue("ingredients").jsonArray.size
                    links.jsonArray.forEach { step ->
                        require(step.jsonArray.distinct().size == step.jsonArray.size)
                        require(step.jsonArray.all {
                            !it.jsonPrimitive.isString && it.jsonPrimitive.intOrNull?.let { index ->
                                index in 0 until ingredientCount
                            } == true
                        })
                    }
                }
            }
            val items = localJson.decodeFromJsonElement(
                kotlinx.serialization.builtins.ListSerializer(Recipe.serializer()),
                root.getValue("recipes"),
            )
            require(items.map { it.id }.distinct().size == items.size)
            val tag = Regex("[a-z]+(?:-[a-z]+)*")
            require(items.all {
                it.id.isNotBlank() && it.id == it.id.trim() && it.title.isNotBlank() && it.minutes >= 0 &&
                    tag.matches(it.role) && (it.meals + it.diets).all(tag::matches) &&
                    it.ingredients.all(String::isNotBlank) && it.steps.all(String::isNotBlank)
            })
            Catalog(items, revision = root.getValue("revision").jsonPrimitive.intOrNull!!)
        }.getOrElse {
            Catalog(emptyList(), "The local catalog could not be read. Your saved state is safe.", valid = false)
        }
    }
}

internal val localPhotoName = Regex("recipe_[a-z0-9_]{1,64}")

data class TodayRecipes(val meal: List<Recipe>, val otherDishes: List<Recipe>, val pantry: List<Recipe>)

fun Catalog.todayRecipes(meal: String, filters: Filters): TodayRecipes {
    val eligible = recipes.filter(filters.copy(meal = "")::matches)
    val matches = eligible.filter { it.role !in setOf("pantry", "dish") && meal in it.meals }
    return TodayRecipes(
        meal = matches,
        otherDishes = if (matches.isEmpty()) eligible.filter { it.role != "pantry" } else emptyList(),
        pantry = if (matches.isEmpty()) eligible.filter { it.role == "pantry" } else emptyList(),
    )
}

object ServingsSerializer : KSerializer<String> {
    override val descriptor: SerialDescriptor = PrimitiveSerialDescriptor("Servings", PrimitiveKind.STRING)
    override fun deserialize(decoder: Decoder): String {
        if (decoder !is JsonDecoder) return decoder.decodeString()
        val primitive = decoder.decodeJsonElement().jsonPrimitive
        require(primitive.isString || (primitive.intOrNull?.let { it >= 0 } == true))
        return primitive.content
    }
    override fun serialize(encoder: Encoder, value: String) = encoder.encodeString(value)
}

@Serializable
data class Filters(
    val meal: String = "",
    val role: String = "",
    val diets: Set<String> = emptySet(),
    val maxMinutes: Int? = null,
) {
    fun matches(recipe: Recipe): Boolean =
        (meal.isEmpty() || meal in recipe.meals) &&
            (role.isEmpty() || role == recipe.role) &&
            recipe.diets.containsAll(diets - "vegetarian") &&
            (maxMinutes == null || (recipe.minutes > 0 && recipe.minutes <= maxMinutes))

    val active: Boolean get() = this != Filters()
}

@Serializable
enum class Tab { TODAY, BROWSE, SAVED }

@Serializable
enum class Screen { HOME, RECIPE, COOK, SUBMISSION, SETTINGS }

@Serializable
data class Draft(
    val id: String = UUID.randomUUID().toString(),
    val title: String = "",
    val ingredients: String = "",
    val steps: String = "",
    val contact: String = "",
    val credit: String = "",
    val permission: Boolean = false,
) {
    fun validationError(): String? = when {
        runCatching { UUID.fromString(id).toString() != id }.getOrDefault(true) -> "The draft ID is invalid. Start a new draft."
        title.isBlank() -> "Add a recipe title."
        ingredients.isBlank() -> "Add the ingredients."
        steps.isBlank() -> "Add the method."
        title.trim().utf8Size() > 160 -> "Keep the title within 160 UTF-8 bytes."
        ingredients.trim().utf8Size() > 4_000 -> "Keep ingredients within 4,000 UTF-8 bytes."
        steps.trim().utf8Size() > 6_000 -> "Keep the method within 6,000 UTF-8 bytes."
        contact.trim().utf8Size() > 254 -> "Keep contact within 254 UTF-8 bytes."
        credit.trim().utf8Size() > 160 -> "Keep credit within 160 UTF-8 bytes."
        !permission -> "Publication permission is required before sending."
        else -> null
    }

    fun request(): SubmissionRequest {
        require(validationError() == null)
        return SubmissionRequest(id, title.trim(), ingredients.trim(), steps.trim(), contact.trim(), credit.trim())
    }
}

@Serializable
data class SubmissionRequest(
    val id: String,
    val title: String,
    val ingredients: String,
    val steps: String,
    val contact: String,
    val credit: String,
    val permission: Boolean = true,
)

@Serializable
data class Receipt(val id: String)

@Serializable
data class AppState(
    val tab: Tab = Tab.TODAY,
    val screen: Screen = Screen.HOME,
    val recipe: Recipe? = null,
    val favorites: Set<String> = emptySet(),
    val filters: Filters = Filters(),
    val filterDraft: Filters? = null,
    val search: String = "",
    val cookStep: Int = 0,
    val checked: Set<Int> = emptySet(),
    val cookingStarted: Boolean = false,
    val cookingFinished: Boolean = false,
    val showIngredients: Boolean = false,
    val draft: Draft = Draft(),
    val receipt: Receipt? = null,
    val telemetryOptIn: Boolean = false,
    val scrolls: Map<String, Int> = emptyMap(),
    val mealSelection: String = "",
    val mealPickerOpen: Boolean = false,
    val browseFilters: Filters = Filters(),
    val savedFilters: Filters = Filters(),
    val browseSearch: String = "",
    val savedSearch: String = "",
    val reviewingDraft: Boolean = false,
    val appearance: Appearance = Appearance.SYSTEM,
    val largerInstructions: Boolean = false,
    val cookingRecipe: Recipe? = null,
    val recipeChecked: Set<Int> = emptySet(),
    val pendingCookingRecipe: Recipe? = null,
) {
    fun filtersFor(tab: Tab = this.tab): Filters = when (tab) {
        Tab.TODAY -> filters
        Tab.BROWSE -> browseFilters
        Tab.SAVED -> savedFilters
    }

    fun withFilters(value: Filters): AppState = when (tab) {
        Tab.TODAY -> copy(filters = value)
        Tab.BROWSE -> copy(browseFilters = value)
        Tab.SAVED -> copy(savedFilters = value)
    }

    fun query(): String = if (tab == Tab.SAVED) savedSearch else browseSearch
    fun withQuery(value: String): AppState =
        if (tab == Tab.SAVED) copy(savedSearch = value) else copy(browseSearch = value)

    fun currentMeal(hour: Int): String = mealSelection.ifEmpty { filters.meal.ifEmpty { mealAt(hour) } }
    val hasDraft: Boolean get() = listOf(draft.title, draft.ingredients, draft.steps, draft.contact, draft.credit).any(String::isNotBlank)

    // Legacy state used the selected recipe as the session snapshot. Capture it
    // before navigation changes selection, without resetting any cooking state.
    val sessionRecipe: Recipe? get() = cookingRecipe ?: recipe?.takeIf { cookingStarted }
    val activeCookingRecipe: Recipe? get() = sessionRecipe?.takeIf {
        cookingStarted && !cookingFinished && it.steps.isNotEmpty()
    }
    val viewingCookingRecipe: Boolean get() = recipe != null && recipe.id == sessionRecipe?.id
    val recipeChecks: Set<Int> get() = if (viewingCookingRecipe) checked else recipeChecked

    fun open(recipe: Recipe): AppState {
        val session = sessionRecipe
        val selected = session?.takeIf { it.id == recipe.id } ?: this.recipe?.takeIf { it.id == recipe.id } ?: recipe
        return copy(
            recipe = selected, cookingRecipe = session, screen = Screen.RECIPE, filterDraft = null,
            recipeChecked = if (this.recipe?.id == selected.id) recipeChecked else emptySet(),
            pendingCookingRecipe = null,
        )
    }

    fun toggleRecipeIngredient(index: Int): AppState {
        if (index !in (recipe?.ingredients?.indices ?: IntRange.EMPTY)) return this
        val next = if (index in recipeChecks) recipeChecks - index else recipeChecks + index
        return if (viewingCookingRecipe) copy(checked = next) else copy(recipeChecked = next)
    }

    fun requestCooking(): AppState {
        val selected = recipe?.takeIf { it.steps.isNotEmpty() } ?: return this
        val active = activeCookingRecipe
        return when {
            active?.id == selected.id -> resumeCooking()
            active != null -> copy(cookingRecipe = active, pendingCookingRecipe = selected)
            else -> beginCooking(selected)
        }
    }

    fun confirmCookingReplacement(): AppState =
        pendingCookingRecipe?.takeIf { it.steps.isNotEmpty() }?.let(::beginCooking) ?: this

    private fun beginCooking(selected: Recipe): AppState = copy(
        recipe = selected, cookingRecipe = selected, screen = Screen.COOK,
        cookStep = 0,
        checked = if (viewingCookingRecipe && cookingFinished) emptySet()
            else if (recipe?.id == selected.id) recipeChecks else emptySet(),
        recipeChecked = emptySet(), cookingStarted = true, cookingFinished = false, showIngredients = false,
        pendingCookingRecipe = null, filterDraft = null, mealPickerOpen = false,
    )

    fun resumeCooking(): AppState {
        val active = activeCookingRecipe ?: return this
        return copy(
            recipe = active, cookingRecipe = active, screen = Screen.COOK,
            pendingCookingRecipe = null, filterDraft = null, mealPickerOpen = false, recipeChecked = emptySet(),
        )
    }

    fun back(): AppState = when {
        pendingCookingRecipe != null -> copy(pendingCookingRecipe = null)
        mealPickerOpen -> copy(mealPickerOpen = false)
        filterDraft != null -> copy(filterDraft = null)
        screen == Screen.SUBMISSION && reviewingDraft -> copy(reviewingDraft = false)
        screen == Screen.COOK -> copy(screen = Screen.RECIPE)
        screen != Screen.HOME -> copy(screen = Screen.HOME)
        else -> this
    }

    fun nextStep(): AppState {
        val active = activeCookingRecipe ?: return this
        val last = active.steps.lastIndex
        return if (cookStep >= last) copy(recipe = active, screen = Screen.RECIPE, cookingFinished = true)
        else copy(cookStep = cookStep + 1)
    }

    fun encoded(): String = localJson.encodeToString(this)

    companion object {
        fun decode(raw: String?): AppState = raw?.let {
            runCatching {
                val decoded = localJson.decodeFromString<AppState>(it)
                val keys = localJson.parseToJsonElement(it).jsonObject.keys
                // Preserve v1's formerly shared choices, then let each destination evolve independently.
                decoded.copy(
                    browseFilters = if ("browseFilters" in keys) decoded.browseFilters else decoded.filters,
                    savedFilters = if ("savedFilters" in keys) decoded.savedFilters else decoded.filters,
                    browseSearch = if ("browseSearch" in keys) decoded.browseSearch else decoded.search,
                    savedSearch = if ("savedSearch" in keys) decoded.savedSearch else decoded.search,
                    recipeChecked = if ("recipeChecked" !in keys && !decoded.cookingStarted) decoded.checked
                        else decoded.recipeChecked,
                )
            }.getOrNull()
        } ?: AppState()
    }
}

@Serializable
enum class Appearance { SYSTEM, LIGHT, DARK }

fun mealAt(hour: Int): String = when (hour) {
    in 5..10 -> "breakfast"
    in 11..15 -> "lunch"
    else -> "dinner"
}

fun String.label(): String = replace('-', ' ').replaceFirstChar { it.titlecase() }

fun String.utf8Size(): Int = toByteArray(Charsets.UTF_8).size
