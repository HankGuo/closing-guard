package com.closingguard.app.cv

import android.graphics.Bitmap
import android.graphics.Color
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

data class CvCheckReport(
    val qualityOk: Boolean,
    val blurVariance: Double,
    val brightness: Double,
    val contrast: Double,
    val qualityReason: String,
    val flameSuspected: Boolean,
    val flameRatio: Double,
    val flameReason: String,
    val dominantAngleDeg: Double?,
    val angleConfidence: Double,
)

/**
 * Pure Kotlin classical-CV cross-check mirroring `server/app/cv.py` with zero external SDK bloat:
 * 1) Laplacian sharpness + exposure/contrast quality gate
 * 2) HSV blue/orange open-flame + dark-room bright hotspot ember detector
 * 3) Sobel gradient orientation histogram for 90° quarter-turn gas/water valve handles
 */
object ClosingCvGate {

    fun analyze(bitmap: Bitmap, computeAngle: Boolean = false): CvCheckReport {
        val maxSide = 320
        val scale = if (maxOf(bitmap.width, bitmap.height) > maxSide) {
            maxSide.toFloat() / maxOf(bitmap.width, bitmap.height).toFloat()
        } else {
            1.0f
        }
        val w = (bitmap.width * scale).roundToInt().coerceAtLeast(16)
        val h = (bitmap.height * scale).roundToInt().coerceAtLeast(16)
        val small = if (w == bitmap.width && h == bitmap.height) bitmap else Bitmap.createScaledBitmap(bitmap, w, h, true)

        val pixels = IntArray(w * h)
        small.getPixels(pixels, 0, w, 0, 0, w, h)
        if (small !== bitmap) small.recycle()

        val gray = DoubleArray(w * h)
        val satMap = FloatArray(w * h)
        var sumLuma = 0.0
        var flameHits = 0
        var brightHotspots = 0
        val hsv = FloatArray(3)

        for (i in pixels.indices) {
            val c = pixels[i]
            val r = Color.red(c)
            val g = Color.green(c)
            val b = Color.blue(c)
            val luma = 0.299 * r + 0.587 * g + 0.114 * b
            gray[i] = luma
            sumLuma += luma
            if (luma >= 240.0) brightHotspots++

            Color.RGBToHSV(r, g, b, hsv)
            satMap[i] = hsv[1]
            val hue = hsv[0] // 0..360 (OpenCV H is 0..180, so OpenCV [85,140] == [170,280], [0,25] == [0,50])
            val sat = hsv[1] * 255f
            val v = hsv[2] * 255f
            val isBlueFlame = hue in 170f..280f && sat >= 80f && v >= 170f
            val isOrangeFlame = hue in 0f..50f && sat >= 120f && v >= 170f
            if (isBlueFlame || isOrangeFlame) flameHits++
        }

        val totalPx = (w * h).toDouble()
        val meanLuma = sumLuma / totalPx
        var varLuma = 0.0
        for (l in gray) {
            val d = l - meanLuma
            varLuma += d * d
        }
        val stdLuma = sqrt(varLuma / totalPx)

        // Discrete 4-neighbor Laplacian variance
        var lapSum = 0.0
        var lapSqSum = 0.0
        var lapCount = 0
        for (y in 1 until h - 1) {
            val row = y * w
            for (x in 1 until w - 1) {
                val idx = row + x
                val lap = gray[idx - w] + gray[idx + w] + gray[idx - 1] + gray[idx + 1] - 4.0 * gray[idx]
                lapSum += lap
                lapSqSum += lap * lap
                lapCount++
            }
        }
        val lapMean = if (lapCount > 0) lapSum / lapCount else 0.0
        val blurVar = if (lapCount > 0) (lapSqSum / lapCount) - lapMean * lapMean else 0.0

        val qualityReasons = mutableListOf<String>()
        if (blurVar < 15.0) qualityReasons.add("画面对焦模糊，请拿稳手机或靠近检查点")
        if (meanLuma < 20.0) qualityReasons.add("画面过暗，请开启右上角补光灯")
        if (meanLuma > 252.0) qualityReasons.add("画面严重过曝，请避开强光直射")
        if (stdLuma < 12.0) qualityReasons.add("画面对比度不足，请对准目标拍摄")

        val flameRatio = flameHits / totalPx
        val hotspotRatio = brightHotspots / totalPx
        val darkFlame = meanLuma < 45.0 && hotspotRatio > 0.0015 && hotspotRatio < 0.12
        val flameSuspected = flameRatio > 0.004 || darkFlame
        val flameReason = when {
            flameRatio > 0.004 -> "火焰颜色交叉检查命中（高饱和蓝/橙火焰占比 ${"%.2f".format(flameRatio * 100)}%）"
            darkFlame -> "暗光余火检测命中（暗场局部强发光点占比 ${"%.2f".format(hotspotRatio * 100)}%）"
            else -> "未检出明火特征"
        }

        var domAngle: Double? = null
        var angleConf = 0.0
        if (computeAngle) {
            val allBuckets = DoubleArray(90)   // 2-degree buckets over [0, 180)
            val leverBuckets = DoubleArray(90) // High-saturation valve handle edges (yellow/red/blue lever)
            var totalAllMag = 0.0
            var totalLeverMag = 0.0
            val x0 = (w * 0.15).toInt().coerceAtLeast(1)
            val x1 = (w * 0.85).toInt().coerceAtMost(w - 2)
            val y0 = (h * 0.15).toInt().coerceAtLeast(1)
            val y1 = (h * 0.85).toInt().coerceAtMost(h - 2)
            for (y in y0..y1) {
                val rPrev = (y - 1) * w
                val rCurr = y * w
                val rNext = (y + 1) * w
                for (x in x0..x1) {
                    val gx = -gray[rPrev + x - 1] + gray[rPrev + x + 1] -
                        2.0 * gray[rCurr + x - 1] + 2.0 * gray[rCurr + x + 1] -
                        gray[rNext + x - 1] + gray[rNext + x + 1]
                    val gy = -gray[rPrev + x - 1] - 2.0 * gray[rPrev + x] - gray[rPrev + x + 1] +
                        gray[rNext + x - 1] + 2.0 * gray[rNext + x] + gray[rNext + x + 1]
                    val mag = hypot(gx, gy)
                    if (mag < 48.0) continue
                    // Line tangent is perpendicular (+90 deg) to gradient normal
                    var lineDeg = (Math.toDegrees(atan2(gy, gx)) + 90.0) % 180.0
                    if (lineDeg < 0) lineDeg += 180.0
                    val bIdx = ((lineDeg / 2.0).toInt()).coerceIn(0, 89)
                    allBuckets[bIdx] += mag
                    totalAllMag += mag

                    val localSat = maxOf(
                        satMap[rCurr + x],
                        satMap[rCurr + x - 1],
                        satMap[rCurr + x + 1],
                        satMap[rPrev + x],
                        satMap[rNext + x],
                    )
                    if (localSat >= 0.35f) {
                        leverBuckets[bIdx] += mag * (0.5 + localSat)
                        totalLeverMag += mag * (0.5 + localSat)
                    }
                }
            }
            val activeBuckets = if (totalLeverMag >= 3500.0) leverBuckets else allBuckets
            val activeTotal = if (totalLeverMag >= 3500.0) totalLeverMag else totalAllMag
            if (activeTotal > 0.0) {
                var bestIdx = 0
                var bestWeight = 0.0
                for (i in activeBuckets.indices) {
                    val prev = activeBuckets[(i + 89) % 90]
                    val next = activeBuckets[(i + 1) % 90]
                    val windowWeight = prev * 0.5 + activeBuckets[i] + next * 0.5
                    if (windowWeight > bestWeight) {
                        bestWeight = windowWeight
                        bestIdx = i
                    }
                }
                domAngle = bestIdx * 2.0
                angleConf = (bestWeight / activeTotal).coerceIn(0.0, 1.0)
            }
        }

        return CvCheckReport(
            qualityOk = qualityReasons.isEmpty(),
            blurVariance = blurVar,
            brightness = meanLuma,
            contrast = stdLuma,
            qualityReason = qualityReasons.joinToString("；"),
            flameSuspected = flameSuspected,
            flameRatio = flameRatio,
            flameReason = flameReason,
            dominantAngleDeg = domAngle,
            angleConfidence = angleConf,
        )
    }

    fun angleDelta(a: Double?, b: Double?): Double? {
        if (a == null || b == null) return null
        val d = abs((a - b) % 180.0)
        return min(d, 180.0 - d)
    }
}
