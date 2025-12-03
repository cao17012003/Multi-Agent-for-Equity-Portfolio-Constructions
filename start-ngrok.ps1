# Script tự động khởi chạy ngrok và hiển thị Public URL
# Usage: .\start-ngrok.ps1

Write-Host "🚀 Đang khởi động ngrok cho Qdrant (port 6333)..." -ForegroundColor Cyan

# Chạy ngrok trong background
Start-Process -FilePath ".\ngrok.exe" -ArgumentList "http", "6333" -WindowStyle Minimized

# Đợi ngrok khởi động
Write-Host "⏳ Đang chờ ngrok khởi động..." -ForegroundColor Yellow
Start-Sleep -Seconds 3

# Lấy public URL
try {
    $tunnels = Invoke-RestMethod -Uri 'http://localhost:4040/api/tunnels'
    $publicUrl = $tunnels.tunnels[0].public_url
    
    Write-Host "`n✅ Ngrok đã chạy thành công!" -ForegroundColor Green
    Write-Host "📡 Public URL: $publicUrl" -ForegroundColor Green
    Write-Host "🔍 Dashboard: http://localhost:4040" -ForegroundColor Cyan
    Write-Host "`n📋 Copy URL này để truy cập Qdrant từ xa:" -ForegroundColor White
    Write-Host "   $publicUrl" -ForegroundColor White -BackgroundColor DarkBlue
    
    # Copy URL vào clipboard
    Set-Clipboard -Value $publicUrl
    Write-Host "`n✨ URL đã được copy vào clipboard!" -ForegroundColor Magenta
    
} catch {
    Write-Host "❌ Lỗi: Không thể lấy thông tin ngrok" -ForegroundColor Red
    Write-Host "   Vui lòng kiểm tra ngrok có đang chạy không" -ForegroundColor Yellow
}

Write-Host "`n⚠️  Nhấn Ctrl+C trong cửa sổ ngrok để dừng" -ForegroundColor Yellow
