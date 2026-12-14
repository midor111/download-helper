package io.github.downloadhelper.mobile

import android.app.Activity
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.View
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.updatePadding

/**
 * Android 15 起强制 edge-to-edge：内容会画到状态栏与手势条下面。
 * 不处理 inset 的结果就是标题压进状态栏、底部 Tab 被手势条压住/裁掉
 * （2026-12-14 真机截图实测）。
 *
 * 做法：
 * 1. 状态栏/导航栏透明 + 浅色背景，状态栏图标与导航条用深色（浅底上才看得见）；
 * 2. 顶部/左右 inset 加在 container（FrameLayout）上：container 背景是页面底色 BG，
 *    状态栏区域因此显示底色，各页的白色圆角纸面自然从系统栏内缩后开始；
 * 3. 底部 inset 不加在 container 上（否则 Tab 栏下面会露出一条灰底），
 *    而是加到 Tab 栏自身的 bottom padding 上——白色 Tab 栏延伸到手势条区域，
 *    图标与文字自然避开手势条。Tab 栏靠 tag "tabBar" 被找到。
 *
 * 单独成文件的原因：这段是系统栏适配，和业务无关；也避免 MainActivity 顶到 20KB 上限。
 */
internal fun Activity.applyEdgeToEdge(container: FrameLayout) {
    WindowCompat.setDecorFitsSystemWindows(window, false)
    @Suppress("DEPRECATION")
    window.statusBarColor = Palette.BG
    @Suppress("DEPRECATION")
    window.navigationBarColor = Color.TRANSPARENT
    val controller = WindowCompat.getInsetsController(window, window.decorView)
    controller.isAppearanceLightStatusBars = true
    controller.isAppearanceLightNavigationBars = true
    window.setBackgroundDrawable(ColorDrawable(Palette.BG))

    ViewCompat.setOnApplyWindowInsetsListener(container) { v, insets ->
        val bars = insets.getInsets(
            WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout(),
        )
        v.updatePadding(left = bars.left, top = bars.top, right = bars.right, bottom = 0)
        val tab = v.findViewWithTag<View>("tabBar")
        if (tab != null) {
            val baseBottom = (12 * resources.displayMetrics.density + 0.5f).toInt()
            tab.setPadding(tab.paddingLeft, tab.paddingTop, tab.paddingRight, baseBottom + bars.bottom)
        }
        insets
    }
    ViewCompat.requestApplyInsets(container)
}
