package org.recipeworkshop.android

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily

@Composable
fun WorkshopTheme(
    appearance: Appearance = Appearance.SYSTEM,
    cooking: Boolean = false,
    content: @Composable () -> Unit,
) {
    val dark = cooking || appearance == Appearance.DARK ||
        (appearance == Appearance.SYSTEM && isSystemInDarkTheme())
    val base = Typography()
    MaterialTheme(
        colorScheme = if (dark) darkColorScheme(
            primary = Color(if (cooking) 0xfff5c65d else 0xffff795b),
            onPrimary = Color(0xff171715),
            primaryContainer = Color(if (cooking) 0xff4b3e25 else 0xff482c27),
            onPrimaryContainer = Color(0xfff7f5ef),
            secondary = Color(0xffff795b),
            background = Color(0xff121311), surface = Color(0xff121311),
            surfaceContainer = Color(0xff20211e), surfaceVariant = Color(0xff292a26),
            onSurface = Color(0xfff7f5ef), onBackground = Color(0xfff7f5ef),
            onSurfaceVariant = Color(0xffbdbcaf), outline = Color(0xff8e8f84),
            outlineVariant = Color(0xff3c3d39),
        ) else lightColorScheme(
            primary = Color(0xffb93819), onPrimary = Color.White,
            primaryContainer = Color(0xfff8e4dc), onPrimaryContainer = Color(0xff79230f),
            secondary = Color(0xff9f3119),
            background = Color(0xfffaf9f6), surface = Color(0xfffaf9f6),
            surfaceContainer = Color.White, surfaceVariant = Color(0xfff1efea),
            onSurface = Color(0xff191918), onBackground = Color(0xff191918),
            onSurfaceVariant = Color(0xff62625e), outline = Color(0xff77756e),
            outlineVariant = Color(0xffe6e4df),
        ),
        typography = base.copy(
            headlineLarge = base.headlineLarge.copy(fontFamily = if (cooking) FontFamily.SansSerif else FontFamily.Serif),
            headlineMedium = base.headlineMedium.copy(fontFamily = FontFamily.Serif),
            headlineSmall = base.headlineSmall.copy(fontFamily = FontFamily.Serif),
            displaySmall = base.displaySmall.copy(fontFamily = FontFamily.Serif),
        ),
        content = content,
    )
}
