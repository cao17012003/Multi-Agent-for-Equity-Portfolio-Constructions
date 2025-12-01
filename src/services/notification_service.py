"""
AutoGen Notification System
"""
import asyncio
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import json

from fastapi import FastAPI, HTTPException
import httpx

logger = logging.getLogger(__name__)

class NotificationType(Enum):
    PRICE_ALERT = "price_alert"
    NEWS_ALERT = "news_alert"
    ANALYSIS_COMPLETE = "analysis_complete"
    TRADE_EXECUTED = "trade_executed"
    SYSTEM_ALERT = "system_alert"

class NotificationPriority(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

@dataclass
class Notification:
    id: str
    user_id: str
    type: NotificationType
    priority: NotificationPriority
    title: str
    message: str
    data: Dict[str, Any]
    created_at: datetime
    sent_at: Optional[datetime] = None
    read_at: Optional[datetime] = None

@dataclass
class AlertRule:
    id: str
    user_id: str
    ticker: str
    type: str  # price_above, price_below, volume_spike, news_alert
    threshold: float
    is_active: bool
    created_at: datetime

class NotificationService:
    """Advanced notification service with multiple channels"""
    
    def __init__(self):
        self.notifications: Dict[str, Notification] = {}
        self.alert_rules: Dict[str, AlertRule] = {}
        self.push_subscriptions: Dict[str, List[str]] = {}
        
    async def send_notification(self, notification: Notification) -> bool:
        """Send notification through all channels"""
        try:
            logger.info(f"📱 Sending notification: {notification.title}")
            
            # Store notification
            self.notifications[notification.id] = notification
            
            # Send through different channels
            tasks = [
                self._send_push_notification(notification),
                self._send_email_notification(notification),
                self._send_sms_notification(notification),
                self._send_webhook_notification(notification)
            ]
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Update sent timestamp
            notification.sent_at = datetime.now()
            
            return True
            
        except Exception as e:
            logger.error(f"Error sending notification: {e}")
            return False
    
    async def _send_push_notification(self, notification: Notification) -> bool:
        """Send push notification"""
        try:
            user_subscriptions = self.push_subscriptions.get(notification.user_id, [])
            
            if not user_subscriptions:
                return True  # No subscriptions, not an error
            
            # Mock push notification service
            logger.info(f"📲 Push notification sent to {len(user_subscriptions)} devices")
            return True
            
        except Exception as e:
            logger.error(f"Error sending push notification: {e}")
            return False
    
    async def _send_email_notification(self, notification: Notification) -> bool:
        """Send email notification"""
        try:
            # Mock email service
            logger.info(f"📧 Email notification sent: {notification.title}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending email notification: {e}")
            return False
    
    async def _send_sms_notification(self, notification: Notification) -> bool:
        """Send SMS notification for high priority alerts"""
        try:
            if notification.priority in [NotificationPriority.HIGH, NotificationPriority.CRITICAL]:
                # Mock SMS service
                logger.info(f"📱 SMS notification sent: {notification.title}")
                return True
            return True
            
        except Exception as e:
            logger.error(f"Error sending SMS notification: {e}")
            return False
    
    async def _send_webhook_notification(self, notification: Notification) -> bool:
        """Send webhook notification"""
        try:
            # Mock webhook service
            logger.info(f"🔗 Webhook notification sent: {notification.title}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending webhook notification: {e}")
            return False
    
    async def create_price_alert(self, user_id: str, ticker: str, alert_type: str, threshold: float) -> str:
        """Create price alert rule"""
        try:
            alert_id = f"alert_{user_id}_{ticker}_{datetime.now().timestamp()}"
            
            alert_rule = AlertRule(
                id=alert_id,
                user_id=user_id,
                ticker=ticker,
                type=alert_type,
                threshold=threshold,
                is_active=True,
                created_at=datetime.now()
            )
            
            self.alert_rules[alert_id] = alert_rule
            
            logger.info(f"🔔 Price alert created: {ticker} {alert_type} {threshold}")
            return alert_id
            
        except Exception as e:
            logger.error(f"Error creating price alert: {e}")
            raise
    
    async def check_price_alerts(self, ticker: str, current_price: float):
        """Check price alerts for a ticker"""
        try:
            for alert_id, rule in self.alert_rules.items():
                if not rule.is_active or rule.ticker != ticker:
                    continue
                
                triggered = False
                message = ""
                
                if rule.type == "price_above" and current_price >= rule.threshold:
                    triggered = True
                    message = f"{ticker} đã vượt ngưỡng {rule.threshold:,.0f} VND (hiện tại: {current_price:,.0f} VND)"
                elif rule.type == "price_below" and current_price <= rule.threshold:
                    triggered = True
                    message = f"{ticker} đã xuống dưới ngưỡng {rule.threshold:,.0f} VND (hiện tại: {current_price:,.0f} VND)"
                
                if triggered:
                    await self._trigger_price_alert(rule, message, current_price)
                    
        except Exception as e:
            logger.error(f"Error checking price alerts for {ticker}: {e}")
    
    async def _trigger_price_alert(self, rule: AlertRule, message: str, current_price: float):
        """Trigger price alert"""
        try:
            notification = Notification(
                id=f"notif_{rule.id}_{datetime.now().timestamp()}",
                user_id=rule.user_id,
                type=NotificationType.PRICE_ALERT,
                priority=NotificationPriority.MEDIUM,
                title=f"Giá cảnh báo: {rule.ticker}",
                message=message,
                data={
                    "ticker": rule.ticker,
                    "current_price": current_price,
                    "threshold": rule.threshold,
                    "alert_type": rule.type
                },
                created_at=datetime.now()
            )
            
            await self.send_notification(notification)
            
            # Deactivate alert after triggering
            rule.is_active = False
            
        except Exception as e:
            logger.error(f"Error triggering price alert: {e}")
    
    async def send_analysis_notification(self, user_id: str, ticker: str, analysis_result: Dict[str, Any]):
        """Send analysis completion notification"""
        try:
            recommendation = analysis_result.get("recommendation", "HOLD")
            confidence = analysis_result.get("confidence", 0.0)
            
            priority = NotificationPriority.MEDIUM
            if recommendation in ["BUY", "SELL"] and confidence > 0.8:
                priority = NotificationPriority.HIGH
            
            notification = Notification(
                id=f"analysis_{user_id}_{ticker}_{datetime.now().timestamp()}",
                user_id=user_id,
                type=NotificationType.ANALYSIS_COMPLETE,
                priority=priority,
                title=f"Phân tích hoàn thành: {ticker}",
                message=f"Khuyến nghị: {recommendation} (Tự tin: {confidence:.1%})",
                data={
                    "ticker": ticker,
                    "analysis": analysis_result
                },
                created_at=datetime.now()
            )
            
            await self.send_notification(notification)
            
        except Exception as e:
            logger.error(f"Error sending analysis notification: {e}")
    
    async def send_trade_notification(self, user_id: str, ticker: str, action: str, quantity: int, price: float):
        """Send trade execution notification"""
        try:
            notification = Notification(
                id=f"trade_{user_id}_{ticker}_{datetime.now().timestamp()}",
                user_id=user_id,
                type=NotificationType.TRADE_EXECUTED,
                priority=NotificationPriority.HIGH,
                title=f"Giao dịch thực hiện: {ticker}",
                message=f"{action} {quantity} cổ phiếu {ticker} với giá {price:,.0f} VND",
                data={
                    "ticker": ticker,
                    "action": action,
                    "quantity": quantity,
                    "price": price
                },
                created_at=datetime.now()
            )
            
            await self.send_notification(notification)
            
        except Exception as e:
            logger.error(f"Error sending trade notification: {e}")
    
    async def get_user_notifications(self, user_id: str, limit: int = 50) -> List[Notification]:
        """Get user notifications"""
        try:
            user_notifications = [
                notif for notif in self.notifications.values()
                if notif.user_id == user_id
            ]
            
            # Sort by created_at descending
            user_notifications.sort(key=lambda x: x.created_at, reverse=True)
            
            return user_notifications[:limit]
            
        except Exception as e:
            logger.error(f"Error getting user notifications: {e}")
            return []
    
    async def mark_notification_read(self, notification_id: str, user_id: str) -> bool:
        """Mark notification as read"""
        try:
            if notification_id in self.notifications:
                notification = self.notifications[notification_id]
                if notification.user_id == user_id:
                    notification.read_at = datetime.now()
                    return True
            return False
            
        except Exception as e:
            logger.error(f"Error marking notification as read: {e}")
            return False

# Global notification service instance
notification_service = NotificationService()

# FastAPI app for notification service
app = FastAPI(title="AutoGen Notification Service", version="1.0.0")

@app.post("/notifications/price-alert")
async def create_price_alert(
    user_id: str,
    ticker: str,
    alert_type: str,
    threshold: float
):
    """Create price alert"""
    try:
        alert_id = await notification_service.create_price_alert(
            user_id, ticker, alert_type, threshold
        )
        return {"alert_id": alert_id, "message": "Price alert created successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/notifications/{user_id}")
async def get_notifications(user_id: str, limit: int = 50):
    """Get user notifications"""
    try:
        notifications = await notification_service.get_user_notifications(user_id, limit)
        return {"notifications": notifications}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/notifications/{notification_id}/read")
async def mark_notification_read(notification_id: str, user_id: str):
    """Mark notification as read"""
    try:
        success = await notification_service.mark_notification_read(notification_id, user_id)
        if success:
            return {"message": "Notification marked as read"}
        else:
            raise HTTPException(status_code=404, detail="Notification not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/notifications/analysis")
async def send_analysis_notification(
    user_id: str,
    ticker: str,
    analysis_result: Dict[str, Any]
):
    """Send analysis notification"""
    try:
        await notification_service.send_analysis_notification(user_id, ticker, analysis_result)
        return {"message": "Analysis notification sent"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/notifications/trade")
async def send_trade_notification(
    user_id: str,
    ticker: str,
    action: str,
    quantity: int,
    price: float
):
    """Send trade notification"""
    try:
        await notification_service.send_trade_notification(user_id, ticker, action, quantity, price)
        return {"message": "Trade notification sent"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8010)
