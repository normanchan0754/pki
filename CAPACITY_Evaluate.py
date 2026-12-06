import math
import numpy as np
import pandas as pd


def analyze_interval_density(
    intervals,
    min_samples=5,
    min_bin_width=1.0,
    max_bin_ratio=0.25,
    peak_ratio=0.50,
    min_peak_count=3,
):
    """
    分析 IntervalSec 的密度、Coverage 與 Multi-Peak。

    核心：
    1. Freedman-Diaconis 決定 Histogram bin width
    2. 找 Local Peaks
    3. 計算每個 Peak 的 Coverage
    4. 判斷是否 Multi-Peak
    5. Peak 1 的 Median 作為主要 Cycle Time
    TOTAL:有效資料總數
    BinWidth:Interval分成區間的大小
    Q1 = 10.625 sec  25% 的 Interval
    Q3 = 12.500 sec  75% 的 Interval
    IQR = 1.875 sec  Interval 分布差異

    MultiPeak = False  是否有多個區間
    PeakCount = 1	   第幾個區間
    CycleTime
    PrimaryCoverage    主要區間覆蓋率
    PrimaryRange	   主要區間範圍
    P90                90% 的 Interval不超過
    Parameters
    ----------
    intervals:
        IntervalSec iterable

    min_samples:
        最少有效資料數

    peak_ratio:
        Local Peak 至少要達到最高 Peak 的比例

        例如 0.50：
        第二個 Peak 必須 >= 第一個 Peak 的 50%

    min_peak_count:
        Peak 最少需要幾筆資料
    """

    values = np.asarray(
        list(intervals),
        dtype=float
    )

    # =====================================================
    # 1. 清理
    # =====================================================
    values = values[
        np.isfinite(values) &
        (values > 0)
    ]

    total_count = len(values)

    if total_count < min_samples:
        return {
            "Total": total_count,
            "MultiPeak": False,
            "PeakCount": 0,
            "Peaks": [],
        }

    values = np.sort(values)

    # =====================================================
    # 2. Percentile
    # =====================================================
    q1 = float(
        np.percentile(values, 25)
    )

    q3 = float(
        np.percentile(values, 75)
    )

    iqr = q3 - q1

    median_value = float(
        np.median(values)
    )

    # =====================================================
    # 3. Bin Width
    # =====================================================
    if iqr > 0:

        bin_width = (
            2 * iqr /
            np.cbrt(total_count)
        )

    else:

        bin_width = (
            median_value * 0.10
        )

    if (
        not np.isfinite(bin_width) or
        bin_width <= 0
    ):
        bin_width = min_bin_width

    bin_width = max(
        bin_width,
        min_bin_width
    )

    max_allowed_width = max(
        median_value * max_bin_ratio,
        min_bin_width
    )

    bin_width = min(
        bin_width,
        max_allowed_width
    )

    # =====================================================
    # 4. Histogram
    # =====================================================
    min_value = float(values[0])
    max_value = float(values[-1])

    bin_count = max(
        1,
        math.ceil(
            (max_value - min_value) /
            bin_width
        )
    )

    bin_index = np.floor(
        (values - min_value) /
        bin_width
    ).astype(int)

    bin_index[
        bin_index >= bin_count
    ] = bin_count - 1

    counts = np.bincount(
        bin_index,
        minlength=bin_count
    )

    # =====================================================
    # 5. 找 Local Peaks
    # =====================================================
    highest_count = int(
        counts.max()
    )

    peaks = []

    for i, count in enumerate(counts):

        count = int(count)

        if count < min_peak_count:
            continue

        # 左右鄰居
        left = (
            counts[i - 1]
            if i > 0
            else 0
        )

        right = (
            counts[i + 1]
            if i < len(counts) - 1
            else 0
        )

        # 必須是局部高點
        if count < left:
            continue

        if count < right:
            continue

        # 必須達到最高 Peak 的一定比例
        if count < highest_count * peak_ratio:
            continue

        peaks.append(i)

    # =====================================================
    # 6. 合併相鄰 Peak
    #
    # 如果 Peak 緊鄰，視為同一個 Peak
    # =====================================================
    merged_peaks = []

    for index in peaks:

        if not merged_peaks:
            merged_peaks.append(index)
            continue

        previous = merged_peaks[-1]

        if index - previous <= 1:

            if counts[index] > counts[previous]:
                merged_peaks[-1] = index

        else:
            merged_peaks.append(index)

    # =====================================================
    # 7. 分析每個 Peak
    # =====================================================
    peak_results = []

    for peak_index in merged_peaks:

        peak_count = int(
            counts[peak_index]
        )

        start =(
            min_value +
            peak_index * bin_width
        )
        end =(
            start +
            bin_width
        )
        peak_values = values[
            bin_index == peak_index
        ]

        if not len(peak_values):
            continue

        peak_median = float(
            np.median(peak_values)
        )

        peak_p90 = float(
            np.percentile(
                peak_values,
                90
            )
        )

        coverage = (
            peak_count /
            total_count *
            100
        )

        peak_results.append({

            "PeakIndex":
                peak_index,

            "Count":
                peak_count,

            "Coverage":
                round(
                    coverage,
                    1
                ),

            "Start":
                round(
                    start,
                    3
                ),

            "End":
                round(
                    end,
                    3
                ),

            "CycleTime":
                round(
                    peak_median,
                    3
                ),

            "P90":
                round(
                    peak_p90,
                    3
                ),

        })

    # =====================================================
    # 8. Peak 排序
    #
    # 第一順位：
    # Count
    #
    # 同樣數量再看 Cycle Time
    # =====================================================
    peak_results.sort(
        key=lambda x: (
            -x["Count"],
            x["CycleTime"],
        )
    )

    # =====================================================
    # 9. Cumulative Coverage
    # =====================================================
    cumulative_count = 0

    for peak in peak_results:

        cumulative_count += \
            peak["Count"]

        peak["CumulativeCoverage"] = round(
            cumulative_count /
            total_count *
            100,
            1
        )

    # =====================================================
    # 10. Multi-Peak 判斷
    # =====================================================
    multi_peak = (
        len(peak_results) >= 2
    )

    # =====================================================
    # 11. 主要 Peak
    # =====================================================
    if peak_results:

        primary = peak_results[0]

        cycle_time = primary["CycleTime"]

        primary_coverage = primary["Coverage"]

        primary_range = (
            primary["Start"],
            primary["End"]
        )

    else:

        cycle_time = None

        primary_coverage = 0

        primary_range = None

    # =====================================================
    # 12. 結果
    # =====================================================
    return {

        "Total":
            total_count,

        "BinWidth":
            round(
                bin_width,
                3
            ),

        "Q1":
            round(
                q1,
                3
            ),

        "Q3":
            round(
                q3,
                3
            ),

        "IQR":
            round(
                iqr,
                3
            ),

        "MultiPeak":
            multi_peak,

        "PeakCount":
            len(peak_results),

        "CycleTime":
            cycle_time,

        "PrimaryCoverage":
            primary_coverage,

        "PrimaryRange":
            primary_range,

        "Peaks":
            peak_results,

    }



def eva_ABC(df, minhours):
    # minhours 少於此數，數據踢除
    # hours 要評估的小時數產
    # STYLE,GROUP,DATE,QTY,HOURS   QTY可以是效率
    df['DATE'] = pd.to_datetime(df['DATE'])
    df = df.sort_values('DATE').reset_index(drop=True)

    # 基礎計算：計算每日實際時產 (QTY PER HOUR)
    df['QTY_PER_HOUR'] = df['QTY'] / df['HOURS']

    # print("--- 數據預處理與清洗 ---")
    # 1. 剔除特殊工時天（例如低於 minhours小時的非常規工作日，避免非持續性生產干擾）
    # 2. 計算單日真實時產

    df_clean = df[(df['QTY'] > 0) & (df['HOURS'] >= minhours)].copy()
    df_clean['SPH'] = df_clean['QTY'] / df_clean['HOURS']
    # 3. 剔除跨天數計數引起的「假象數據」（如時產大於25件/小時，或低於5件/小時的異常）
    #df_clean = df_clean[(df_clean['SPH'] >= 5) & (df_clean['SPH'] <= 25)]

    # 4. 剔除工作時間不足 6 小時的非完整生產日（如 4/7, 4/22）
    #df_clean = df_clean[df_clean['HOURS'] >= 6.0]
    # 找出 5% 和 95% 位置的临界值
    low_limit = df_clean['SPH'].quantile(0.05)
    high_limit = df_clean['SPH'].quantile(0.95)

    # 【清洗数据】只保留中间 90% 的常规数据，过滤掉极端的 5% 异常值
    df_clean = df_clean[(df_clean['SPH'] >= low_limit) & (df_clean['SPH'] <= high_limit)]


    # print(f"原始數據天數: {len(df)} 天 -> 清洗後常規天數: {len(df_clean)} 天")

    # =====================================================================
    # 指標 B：綜合歷史時產 (微觀工時累計平均)
    # =====================================================================
    # 特點：總產量 / 總工時。適合考量了換款損失後的整個訂單週期粗估。
    index_B_overall = df_clean['QTY'].sum() / df_clean['HOURS'].sum()

    # =====================================================================
    # 指標 A：穩定期的真實能力（滾動近期加權法）
    # =====================================================================
    # 排產核心邏輯：員工越做越熟練。取最近 5 天的常規產能給予 70% 權重，歷史大盤給予 30% 權重。
    recent_5_days = df_clean.tail(5)
    index_A_recent_avg = recent_5_days['QTY'].sum() / recent_5_days['HOURS'].sum()

    # 滾動加權融合
    weight_recent = 0.70
    weight_historical = 0.30
    index_A_stable = (index_A_recent_avg * weight_recent) + (index_B_overall * weight_historical)

    # =====================================================================
    # 指標 C：極限標桿能力（排除極端單一高值後的極限）
    # =====================================================================
    # 為了避免單天清尾數或提前備料導致的產量虛高（如 5/14 的 19.73），取時產前 20% 分位數作為極限標桿
    index_C_limit = df_clean['QTY_PER_HOUR'].quantile(0.8)

    # print("\n--- 產能評估結果 ---")
    # print(f"【指標 A - 穩定真實能力 (排產推薦)】: {index_A_stable:.2f} 件/小時")
    # print(f"【指標 B - 綜合歷史能力 (大盤平均)】: {index_B_overall:.2f} 件/小時")
    # print(f"【指標 C - 極限標桿能力 (精益天花板)】: {index_C_limit:.2f} 件/小時")
    #
    # print("\n--- 實際排產應用預覽（按每日 小時標準工時） ---")
    #
    # print(f"下一單前期（爬坡預估，按指標 B）: 8小時預估日產 {standard_hours * index_B_overall:.0f} 件/天")
    # print(f"下一單後期（穩產預估，按指標 A）: 8小時預估日產 {standard_hours * index_A_stable:.0f} 件/天")
    #
    # print("--- 分款式、分階段產能評估 ---")
    standard_hours = 8
    recent_sph = None
    for style, group in df_clean.groupby('STYLE'):
        # print(f"\n款式: {style}")
        total_days = len(group)

        if total_days <= 10:
            # 新上線款式：直接取整體平均（因為數據全在爬坡/短期內）
            stable_sph = group['QTY'].sum() / group['HOURS'].sum()
            # print(f"  [新上線/短單模式] 預估時產: {stable_sph:.2f} 件/小時")
        else:
            # 長單款式：區分「歷史大盤」與「近期熟練期」
            historical_sph = group['QTY'].sum() / group['HOURS'].sum()
            recent_5_days = group.tail(5)
            recent_sph = recent_5_days['QTY'].sum() / recent_5_days['HOURS'].sum()
            # 滾動加權
            final_sph = (recent_sph * 0.7) + (historical_sph * 0.3)
            # print(f"  [長單成熟模式] 歷史大盤時產: {historical_sph:.2f} 件/小時")
            # print(f"  [長單成熟模式] 近期熟練時產: {recent_sph:.2f} 件/小時")
            # print(f"  👉【最終排產推薦時產】: {final_sph:.2f} 件/小時")

    #row = [s, A, B, C, C * 8, C * 9.5]
    return index_A_stable,index_B_overall,(recent_sph if recent_sph else index_C_limit)

