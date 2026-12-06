def json_safe(value):
    from datetime import date, datetime

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, dict):
        return {
            key: json_safe(val)
            for key, val in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [
            json_safe(item)
            for item in value
        ]
    return value
def execute(data, context):
    from datetime import date
    from pki.progress import Progress
    from pki.models import AnalysisResult
    from pki.search.services.delivery import get_delivery_risk

    task_id = data["task"]

    with Progress(
            task=task_id,
            module="DELIVERY_RISK",
            total=100,
            message="Starting..."
    ) as progress:

        try:
            progress.log("開始貨期風險分析")

            # ==================================================
            # 1. 執行真正的貨期風險分析
            # ==================================================
            result = get_delivery_risk(
                date=date.today(),
                limit=20,
            )

            orders = result.get("orders", [])
            summary = result.get("summary", {})

            progress.log(
                f"完成貨期分析，共 {len(orders)} 筆"
            )

            # ==================================================
            # 2. 清除今天舊的貨期分析結果
            # ==================================================
            today = date.today()

            AnalysisResult.objects.filter(
                analysis_date=today,
                category="DELIVERY",
            ).delete()

            progress.log(
                "清理舊貨期分析結果"
            )

            # ==================================================
            # 3. 建立 AnalysisResult
            # ==================================================
            analysis_objects = []

            risk_score = {
                "HIGH": 90,
                "MEDIUM": 60,
                "LOW": 20,
                "UNKNOWN": 0,
            }

            for item in orders:

                risk = item.get("risk", "UNKNOWN")

                style = item.get("style") or ""
                ftystyle = item.get("ftystyle") or ""
                mpo = item.get("mpo") or ""
                po = item.get("delivery_date") or "AAAA"
                line = item.get("line") or ""

                delivery_date = item.get("delivery_date")
                remaining_qty = item.get("remaining_qty")

                expected_delay_days = item.get(
                    "expected_delay_days"
                )

                risk_reason = item.get(
                    "risk_reason",
                    ""
                )

                plan_vs_actual = item.get(
                    "plan_vs_actual",
                    ""
                )

                delivery_status = item.get(
                    "delivery_status",
                    ""
                )

                # --------------------------------------------------
                # 標題
                # --------------------------------------------------
                if risk == "HIGH":
                    title = f"{line} 貨期高風險"

                elif risk == "MEDIUM":
                    title = f"{line} 貨期注意"

                elif risk == "LOW":
                    title = f"{line} 貨期正常"

                else:
                    title = f"{line} 貨期資料異常"

                # --------------------------------------------------
                # 結論文字
                # --------------------------------------------------
                if risk == "HIGH":

                    if expected_delay_days:
                        message = (
                            f"{style} 預計延期 "
                            f"{expected_delay_days} 個工作日。"
                        )
                    else:
                        message = (
                            f"{style} 存在貨期延期風險。"
                        )

                elif risk == "MEDIUM":

                    message = (
                        f"{style} 生產進度接近客戶交期，"
                        f"安全緩衝不足。"
                    )

                elif risk == "LOW":

                    message = (
                        f"{style} 目前預計可以在客戶交期前完成。"
                    )

                else:

                    message = (
                        f"{style} 暫時無法完整判斷貨期風險。"
                    )

                # --------------------------------------------------
                # 原因
                # --------------------------------------------------
                reason_map = {
                    "PLAN_AND_ACTUAL_DELAY":
                        "Plan 預測與實際產能預測均顯示延期。",
                    "ACTUAL_CAPACITY_BELOW_REQUIRED":
                        "目前實際產能不足以支撐客戶交期。",
                    "PLAN_DELAY":
                        "目前排程預測完成日晚於客戶交期。",
                    "TIGHT_DELIVERY":
                        "預計完成日接近客戶交期，安全緩衝不足。",
                    "NO_LINE":
                        "找不到對應生產 LINE。",
                    "NO_PLAN":
                        "找不到有效的未來生產排程。",
                    "NO_PLAN_AND_NO_CAPACITY":
                        "沒有有效生產排程，同時沒有可用的實際產能。",
                    "ACTUAL_CAPACITY_UNAVAILABLE":
                        "目前沒有可用的實際生產能力資料。",
                    "ON_TRACK":
                        "目前排程及實際產能預測均可支撐交期。",
                }

                reason = reason_map.get(
                    risk_reason,
                    risk_reason or "無"
                )

                # --------------------------------------------------
                # 建議
                # --------------------------------------------------
                if risk == "HIGH":
                    suggestion = (
                        "建議列入今日高風險追蹤，"
                        "優先確認 LINE 生產能力及排程。"
                    )

                elif risk == "MEDIUM":
                    suggestion = (
                        "建議持續追蹤生產進度，"
                        "避免後續轉為延期。"
                    )

                elif risk == "LOW":
                    suggestion = (
                        "目前無需特別處理，持續正常追蹤即可。"
                    )

                else:
                    suggestion = (
                        "建議補充 LINE、Plan 或實際產能資料。"
                    )

                # --------------------------------------------------
                # 完整分析資料
                # --------------------------------------------------
                analysis_data = json_safe(
                    {"ftystyle": ftystyle, "mpo": mpo, "po": po, "line": line, "delivery_date": delivery_date,
                        "remaining_qty": remaining_qty, "plan": item.get("plan", {}), "actual": item.get("actual", {}),
                        "risk": risk, "risk_reason": risk_reason, "plan_vs_actual": plan_vs_actual,
                        "expected_delay_days": expected_delay_days, "delivery_status": delivery_status, })

                analysis_objects.append(
                    AnalysisResult(
                        category="DELIVERY",
                        level=risk,
                        score=risk_score.get(risk, 0),
                        title=title,
                        message=message,
                        reason=reason,
                        suggestion=suggestion,
                        factory=line,
                        style=style,
                        buy=po,
                        data=analysis_data,
                        analysis_date=today,
                    )
                )

            # ==================================================
            # 4. 批量寫入
            # ==================================================
            if analysis_objects:
                AnalysisResult.objects.bulk_create(
                    analysis_objects
                )

            progress.log(
                f"完成寫入 {len(analysis_objects)} 筆分析結果"
            )

            # ==================================================
            # 5. Summary
            # ==================================================
            progress.log(
                f"貨期分析完成："
                f"HIGH={summary.get('high', 0)}, "
                f"MEDIUM={summary.get('medium', 0)}, "
                f"LOW={summary.get('low', 0)}, "
                f"UNKNOWN={summary.get('unknown', 0)}"
            )

            progress.log(
                "貨期風險分析完成"
            )

            progress.log("所有任務執行完畢。")

        except Exception as e:

            progress.log(
                f"貨期風險分析錯誤：{str(e)}",
                level="ERROR"
            )

            raise