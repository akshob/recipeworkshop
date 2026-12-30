package org.recipeworkshop.android

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInWindow
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.window.layout.FoldingFeature

data class FoldSpace(val start: Dp, val end: Dp, val horizontal: Boolean)

@Composable
private fun space(fold: FoldingFeature?, origin: Offset, width: Dp, height: Dp): FoldSpace? {
    if (fold == null || (!fold.isSeparating && fold.occlusionType != FoldingFeature.OcclusionType.FULL)) return null
    val density = LocalDensity.current
    val horizontal = fold.orientation == FoldingFeature.Orientation.HORIZONTAL
    val start = with(density) { (if (horizontal) fold.bounds.top - origin.y else fold.bounds.left - origin.x).toDp() }
    val end = with(density) { (if (horizontal) fold.bounds.bottom - origin.y else fold.bounds.right - origin.x).toDp() }
    val limit = if (horizontal) height else width
    if (start <= 0.dp || end >= limit) return null
    return FoldSpace(start, end.coerceAtLeast(start), horizontal)
}

/** Fully open, non-occluding creases deliberately have no gutter. */
@Composable
fun AdaptivePanes(
    fold: FoldingFeature?,
    first: @Composable () -> Unit,
    second: @Composable () -> Unit,
    compact: @Composable () -> Unit,
) {
    var origin by remember { mutableStateOf(Offset.Zero) }
    BoxWithConstraints(Modifier.fillMaxSize().onGloballyPositioned { origin = it.positionInWindow() }) {
        val split = space(fold, origin, maxWidth, maxHeight)
        val left = split?.takeUnless { it.horizontal }?.start ?: (maxWidth / 2)
        val rightStart = split?.takeUnless { it.horizontal }?.end ?: left
        val wide = maxWidth >= 720.dp && left >= 280.dp && maxWidth - rightStart >= 280.dp &&
            LocalDensity.current.fontScale <= 1.35f && split?.horizontal != true
        if (wide) {
            Row(Modifier.fillMaxSize()) {
                Box(Modifier.width(left).fillMaxHeight()) { first() }
                Spacer(Modifier.width(rightStart - left))
                Box(Modifier.weight(1f).fillMaxHeight()) { second() }
            }
        } else SafeSinglePane(fold, compact)
    }
}

@Composable
fun SafeSinglePane(fold: FoldingFeature?, content: @Composable () -> Unit) {
    var origin by remember { mutableStateOf(Offset.Zero) }
    BoxWithConstraints(Modifier.fillMaxSize().onGloballyPositioned { origin = it.positionInWindow() }) {
        val split = space(fold, origin, maxWidth, maxHeight)
        val availableWidth = maxWidth
        val availableHeight = maxHeight
        when {
            split == null -> content()
            split.horizontal -> Column {
                if (availableHeight - split.end >= split.start) {
                    Spacer(Modifier.height(split.end))
                    Box(Modifier.height(availableHeight - split.end)) { content() }
                } else Box(Modifier.height(split.start)) { content() }
            }
            else -> Row {
                if (availableWidth - split.end > split.start) {
                    Spacer(Modifier.width(split.end))
                    Box(Modifier.width(availableWidth - split.end)) { content() }
                } else Box(Modifier.width(split.start)) { content() }
            }
        }
    }
}

@Composable
fun TabletopOr(
    fold: FoldingFeature?,
    step: @Composable () -> Unit,
    controls: @Composable () -> Unit,
    fallback: @Composable () -> Unit,
) {
    var origin by remember { mutableStateOf(Offset.Zero) }
    BoxWithConstraints(Modifier.fillMaxSize().onGloballyPositioned { origin = it.positionInWindow() }) {
        val split = space(fold, origin, maxWidth, maxHeight)?.takeIf { it.horizontal }
        if (fold?.state == FoldingFeature.State.HALF_OPENED && split != null &&
            split.start >= 180.dp && maxHeight - split.end >= 240.dp &&
            LocalDensity.current.fontScale <= 1.35f
        ) {
            Column(Modifier.fillMaxSize()) {
                Box(Modifier.height(split.start)) { step() }
                Spacer(Modifier.height(split.end - split.start))
                Box(Modifier.weight(1f)) { controls() }
            }
        } else fallback()
    }
}
