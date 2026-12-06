#ifndef ACTIVITYCOORDINATOR_H
#define ACTIVITYCOORDINATOR_H

#include <QDateTime>
#include <QList>
#include <QLocalServer>
#include <QObject>
#include <QTimer>

class QLocalSocket;

/**
 * Координатор активности. Слушает QLocalServer "engineering_re_activity".
 * Дочерние процессы (gantt_editor) подключаются и шлют heartbeat
 * при активности пользователя (движение мыши, клик, ввод).
 *
 * Если от всех клиентов нет heartbeat > timeout (30 мин) — эмитит
 * sessionTimeout(). MainWindow закрывает окна, показывает AuthWindow.
 */
class ActivityCoordinator : public QObject
{
    Q_OBJECT
public:
    explicit ActivityCoordinator(QObject* parent = nullptr);
    ~ActivityCoordinator();

    bool listen();
    void stop();

    void setServerName(const QString& name)
    {
        m_serverName = name;
    }
    void setTimeoutMinutes(int minutes)
    {
        m_timeoutMinutes = minutes;
    }

    // Ручная отметка активности (из main: пользователь кликнул/ввёл)
    void notifyLocalActivity();

signals:
    void sessionTimeout();
    void activityUpdated(const QDateTime& lastActivity);

private slots:
    void onNewConnection();
    void onClientDisconnected();
    void onClientReadyRead();
    void checkTimeout();

private:
    QLocalServer* m_server;
    QString m_serverName = "engineering_re_activity";
    int m_timeoutMinutes = 30;
    QList<QLocalSocket*> m_clients;
    QDateTime m_lastActivity;
    QTimer* m_timeoutTimer;
};

#endif // ACTIVITYCOORDINATOR_H
