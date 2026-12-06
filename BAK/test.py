import pandas as pd

# 模擬 SHEET1 數據
sheet1_data = {
    'LINE': ['A1']*15,
    'STYLE': ['BLANK', 'BLANK', 'NF0A8D1D', 'NF0A8D1D', 'BLANK',
             'BLANK', 'BLANK', 'BLANK', 'NP0A88T9', 'NP0A88T9',
             'BLANK', 'BLANK', 'NP0A88T9', 'NP0A88T9', 'NP0A88T9'],
    'DATE': ['2025-03-25', '2025-03-26', '2025-03-27', '2025-03-28', '2025-03-29',
            '2025-03-31', '2025-04-01', '2025-04-02', '2025-04-03', '2025-04-04',
            '2025-04-05', '2025-04-07', '2025-04-08', '2025-04-09', '2025-04-10'],
    'QTY': [1, 2, 3, 4, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12]
}

# 創建 DataFrame
df = pd.DataFrame(sheet1_data)
df['DATE'] = pd.to_datetime(df['DATE'])

# 按日期排序
df = df.sort_values(['LINE','DATE'])

# 計算日期差異和 STYLE 變化
df['date_diff'] = df['DATE'].diff().dt.days.fillna(0)
print(df)
df['style_change'] = (df['STYLE'] != df['STYLE'].shift()).fillna(False)
print(df)
# 使用 cumsum 創建組別標識
# 當 STYLE 改變或日期間隔超過1天時創建新組
df['group'] = (df['style_change'] | (df['date_diff'] > 1)).cumsum()
print(df)
# 按組別聚合
result_df = df.groupby(['LINE', 'STYLE', 'group']).agg({
    'DATE': ['min', 'max'],
    'QTY': 'sum'
}).reset_index()

# 重命名列
result_df.columns = ['LINE', 'STYLE', 'group', 'DATE_BEGIN', 'DATE_END', 'QTY']

# 移除臨時的 group 列並格式化日期
result_df = result_df[['LINE', 'STYLE', 'DATE_BEGIN', 'DATE_END', 'QTY']]
result_df['DATE_BEGIN'] = result_df['DATE_BEGIN'].dt.strftime('%Y-%m-%d')
result_df['DATE_END'] = result_df['DATE_END'].dt.strftime('%Y-%m-%d')

# 顯示結果
print(result_df)