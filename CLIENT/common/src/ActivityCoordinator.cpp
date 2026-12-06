#include "ActivityCoordinator.h"

#include <QDebug>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>

ActivityCoordinator::ActivityCoordinator(QObject* parent) : QObject(parent), m_server(new QLocalServer(this)), m_lastActivity(QDateTime::currentDateTime())
{
    connect(m_server, &QLocalServer::newConnection, this, &ActivityCoordinator::onNewConnection);

    m_timeoutTimer = new QTimer(this);
    m_timeoutTimer->setInterval(60 * 1000); // проверка раз в минуту
    connect(m_timeoutTimer, &QTimer::timeout, this, &ActivityCoordinator::checkTimeout);
}

ActivityCoordinator::~ActivityCoordinator()
{
    stop();
}

bool ActivityCoordinator::listen()
{
    QLocalServer::removeServer(m_serverName);
    if (!m_server->listen(m_serverName))
    {
        qWarning() << "[ActivityCoordinator] listen failed:" << m_server->errorString();
        return false;
    }
    qDebug() << "[ActivityCoordinator] listening on" << m_serverName;
    m_lastActivity = QDateTime::currentDateTime();
    m_timeoutTimer->start();
    return true;
}

void ActivityCoordinator::stop()
{
    m_timeoutTimer->stop();
    m_server->close();
    for (auto* c : m_clients)
    {
        c->disconnectFromServer();
        c->deleteLater();
    }
    m_clients.clear();
}

void ActivityCoordinator::notifyLocalActivity()
{
    m_lastActivity = QDateTime::currentDateTime();
    emit activityUpdated(m_lastActivity);
}

void ActivityCoordinator::onNewConnection()
{
    while (m_server->hasPendingConnections())
    {
        QLocalSocket* socket = m_server->nextPendingConnection();
        m_clients.append(socket);
        connect(socket, &QLocalSocket::disconnected, this, &ActivityCoordinator::onClientDisconnected);
        connect(socket, &QLocalSocket::readyRead, this, &ActivityCoordinator::onClientReadyRead);
        qDebug() << "[ActivityCoordinator] client connected, total =" << m_clients.size();
        notifyLocalActivity();
    }
}

void ActivityCoordinator::onClientDisconnected()
{
    QLocalSocket* socket = qobject_cast<QLocalSocket*>(sender());
    if (socket)
    {
        m_clients.removeAll(socket);
        socket->deleteLater();
    }
    qDebug() << "[ActivityCoordinator] client disconnected, total =" << m_clients.size();
    notifyLocalActivity();
}

void ActivityCoordinator::onClientReadyRead()
{
    QLocalSocket* socket = qobject_cast<QLocalSocket*>(sender());
    if (!socket)
        return;

    QByteArray buffer = socket->readAll();
    int idx;
    while ((idx = buffer.indexOf('\n')) >= 0)
    {
        QByteArray line = buffer.left(idx);
        buffer.remove(0, idx + 1);
        if (line.isEmpty())
            continue;

        QJsonDocument doc = QJsonDocument::fromJson(line);
        if (!doc.isObject())
            continue;
        QJsonObject obj = doc.object();
        QString action = obj.value("action").toString();

        if (action == "heartbeat")
        {
            notifyLocalActivity();
        }
    }
}

void ActivityCoordinator::checkTimeout()
{
    if (m_clients.isEmpty() && m_lastActivity.isValid())
    {
        // нет клиентов — но main сам может быть активен (notifyLocalActivity)
    }
    QDateTime now = QDateTime::currentDateTime();
    qint64 elapsedSec = m_lastActivity.secsTo(now);
    if (elapsedSec >= m_timeoutMinutes * 60)
    {
        qWarning() << "[ActivityCoordinator] session timeout:" << elapsedSec << "sec since last activity";
        m_timeoutTimer->stop();
        emit sessionTimeout();
    }
}
