#ifndef ACTIVITYCLIENT_H
#define ACTIVITYCLIENT_H

#include <QDateTime>
#include <QLocalSocket>
#include <QObject>
#include <QTimer>

/**
 * Клиент активности (дочерние процессы: gantt_editor).
 * Подключается к QLocalServer "engineering_re_activity".
 * Шлёт heartbeat каждые 30 сек, если была активность пользователя
 * (движение мыши, клик, ввод).
 */
class ActivityClient : public QObject
{
    Q_OBJECT
public:
    explicit ActivityClient(QObject* parent = nullptr);
    ~ActivityClient();

    void setServerName(const QString& name)
    {
        m_serverName = name;
    }
    void start();
    void stop();

    // Ручная отметка активности (из gantt_editor: любое действие пользователя)
    void notifyActivity();

signals:
    void disconnectedFromCoordinator();

protected:
    // Перехват событий приложения (клик, ввод, движение мыши, wheel, touch)
    bool eventFilter(QObject* obj, QEvent* event) override;

private slots:
    void onConnected();
    void onDisconnected();
    void onError(QLocalSocket::LocalSocketError err);
    void sendHeartbeat();
    void tryReconnect();

private:
    QLocalSocket* m_socket;
    QString m_serverName = "engineering_re_activity";
    QTimer* m_heartbeatTimer;
    QTimer* m_reconnectTimer;
    QDateTime m_lastActivity;
    bool m_activityPending = false;
    bool m_eventFilterInstalled = false;
};

#endif // ACTIVITYCLIENT_H
