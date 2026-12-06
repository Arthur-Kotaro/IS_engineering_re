#include "ActivityClient.h"

#include <QCoreApplication>
#include <QDebug>
#include <QEvent>
#include <QJsonDocument>
#include <QJsonObject>

ActivityClient::ActivityClient(QObject* parent) : QObject(parent), m_socket(new QLocalSocket(this)), m_lastActivity(QDateTime::currentDateTime())
{
    m_heartbeatTimer = new QTimer(this);
    m_heartbeatTimer->setInterval(30 * 1000);
    connect(m_heartbeatTimer, &QTimer::timeout, this, &ActivityClient::sendHeartbeat);

    m_reconnectTimer = new QTimer(this);
    m_reconnectTimer->setSingleShot(true);
    connect(m_reconnectTimer, &QTimer::timeout, this, &ActivityClient::tryReconnect);

    connect(m_socket, &QLocalSocket::connected, this, &ActivityClient::onConnected);
    connect(m_socket, &QLocalSocket::disconnected, this, &ActivityClient::onDisconnected);
    connect(m_socket, &QLocalSocket::errorOccurred, this, &ActivityClient::onError);
}

ActivityClient::~ActivityClient()
{
    stop();
}

void ActivityClient::start()
{
    m_socket->connectToServer(m_serverName);
    m_heartbeatTimer->start();

    if (!m_eventFilterInstalled)
    {
        QCoreApplication* app = QCoreApplication::instance();
        if (app)
        {
            app->installEventFilter(this);
            m_eventFilterInstalled = true;
            qDebug() << "[ActivityClient] eventFilter installed";
        }
    }
}

void ActivityClient::stop()
{
    if (m_eventFilterInstalled)
    {
        QCoreApplication* app = QCoreApplication::instance();
        if (app)
        {
            app->removeEventFilter(this);
        }
        m_eventFilterInstalled = false;
    }
    m_heartbeatTimer->stop();
    m_reconnectTimer->stop();
    m_socket->disconnectFromServer();
}

void ActivityClient::notifyActivity()
{
    m_lastActivity = QDateTime::currentDateTime();
    m_activityPending = true;
}

bool ActivityClient::eventFilter(QObject* obj, QEvent* event)
{
    Q_UNUSED(obj)
    switch (event->type())
    {
    case QEvent::MouseButtonPress:
    case QEvent::MouseButtonDblClick:
    case QEvent::KeyPress:
    case QEvent::Wheel:
    case QEvent::TouchBegin:
        notifyActivity();
        break;
    default:
        break;
    }
    return false;
}

void ActivityClient::onConnected()
{
    qDebug() << "[ActivityClient] connected to coordinator";
    m_activityPending = true;
    sendHeartbeat();
}

void ActivityClient::onDisconnected()
{
    qDebug() << "[ActivityClient] disconnected from coordinator";
    emit disconnectedFromCoordinator();
    if (m_heartbeatTimer->isActive())
    {
        m_reconnectTimer->start(5000);
    }
}

void ActivityClient::onError(QLocalSocket::LocalSocketError err)
{
    Q_UNUSED(err)
    qDebug() << "[ActivityClient] socket error:" << m_socket->errorString();
    if (m_heartbeatTimer->isActive())
    {
        m_reconnectTimer->start(5000);
    }
}

void ActivityClient::sendHeartbeat()
{
    if (m_socket->state() != QLocalSocket::ConnectedState)
        return;
    if (!m_activityPending)
        return;

    QJsonObject obj;
    obj["action"] = "heartbeat";
    QByteArray data = QJsonDocument(obj).toJson(QJsonDocument::Compact) + "\n";
    m_socket->write(data);
    m_socket->flush();
    m_activityPending = false;
    qDebug() << "[ActivityClient] heartbeat sent";
}

void ActivityClient::tryReconnect()
{
    if (m_socket->state() == QLocalSocket::UnconnectedState)
    {
        qDebug() << "[ActivityClient] reconnecting to coordinator";
        m_socket->connectToServer(m_serverName);
    }
}
