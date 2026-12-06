from django import template

register = template.Library()

@register.filter
def get_matrix_value(matrix_dict, style_size):
    """
    從矩陣字典中獲取值
    matrix_dict: 矩陣數據字典
    style_size: 格式為 "style_id:size_id" 的字符串
    """
    print(matrix_dict)
    try:
        col_id, size_id = col_size.split(':')
        key = f"{col_id}_{size_id}"
        return matrix_dict.get(key, 0)
    except:
        return 0