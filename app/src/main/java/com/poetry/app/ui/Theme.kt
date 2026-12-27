package com.poetry.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** 宣纸 + 朱砂 + 墨色的浅色主题 */
private val PaperColors = lightColorScheme(
    primary = Color(0xFF9C3D2E),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFF7DFD7),
    onPrimaryContainer = Color(0xFF43130A),
    secondary = Color(0xFF4C635C),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFD5E7E0),
    onSecondaryContainer = Color(0xFF10231E),
    tertiary = Color(0xFF7A5B1E),
    onTertiary = Color(0xFFFFFFFF),
    background = Color(0xFFF8F4EC),
    onBackground = Color(0xFF26211B),
    surface = Color(0xFFFFFCF7),
    onSurface = Color(0xFF26211B),
    surfaceVariant = Color(0xFFEFE8DC),
    onSurfaceVariant = Color(0xFF5D5347),
    outline = Color(0xFFD8CFBE),
    outlineVariant = Color(0xFFE7E0D3),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFFDF9F2),
    surfaceContainer = Color(0xFFF9F4EA),
    surfaceContainerHigh = Color(0xFFF4EEE2),
    surfaceContainerHighest = Color(0xFFEEE7DA),
)

@Composable
fun PoetryTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = PaperColors,
        typography = Typography(),
        content = content,
    )
}
