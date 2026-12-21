def execute(data, context):
    """CMD = EXCEPTION_BOARD：計算異常總表，結果存回任務的 data"""
    from pki.views_exception import build_sections

    task = data['task']  # TaskProgress 物件
    task.data = {'sections': build_sections(data.get('progress'))}
    task.save(update_fields=['data'])
