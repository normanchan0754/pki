django.jQuery(document).ready(function($) {
    // 監聽 DetailInline 表單中特定元素的 focus 事件

    $(document).on('focus', '.inline-group .tabular tbody tr:not(.form-row.empty-form) .field-size_text input, .inline-group .stacked .inline-related:not(.empty-form) .field-your_field input', function() {
        var $row = $(this).closest('.form-row, .inline-related'); // 获取当前 Inline 表单行
        var mc_partsId = $('#style_text_choices').val() || $('.object-id').text(); // 获取 Master 模型的 ID (如果已存在)

        // 检查是否已经初始化过，避免重复初始化
        if ($row.data('initialized')) {
            return;
        }
        $row.data('initialized', true);

        // 在这里执行您的数据初始化逻辑
        // console.log('Focus on a DetailInline field. Master ID:', mc_partsId);

        // 示例：根据 Master ID 或其他信息获取数据并填充当前行的其他字段
        if (mc_partsId) {
            $.ajax({
                url: '/admin/your_app/get_detail_data/', // 您的后端 API 接口
                data: { master_id: mc_partsId },
                dataType: 'json',
                success: function(data) {
                    // 假设您的 API 返回一个包含要填充的数据的对象
                    $row.find('.field-description input').val(data.default_description);
                    $row.find('.field-value input').val(data.default_value);
                    // ... 填充其他字段
                },
                error: function(xhr, status, error) {
                    console.error('Error fetching detail data:', error);
                }
            });
        } else {
            // 如果 Master 尚未保存，您可能需要使用其他方式初始化
            console.log('Master not yet saved.');
            // 可以设置一些默认值
            $row.find('.field-description input').val('Default Description');
        }
    });
});