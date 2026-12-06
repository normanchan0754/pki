#D:\DWEB\normanenv\Scripts\python.exe D:\DWEB\manage.py sync_vercel_blob
#python manage.py sync_vercel_blob --folder uploads/2024  傳入參數
# 1. 切換磁碟與目錄
#python manage.py help
d:
cd D:\DWEB

# 2. 啟動虛擬環境
normanenv\Scripts\activate

# 3. 執行指令
python manage.py .\pki\management\commands\dailyupdate
python manage.py .\pki\dailyupdate


python manage.py dailyupdate