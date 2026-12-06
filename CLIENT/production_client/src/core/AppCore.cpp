#include "AppCore.h"

#include "TokenRefreshServer.h"
#include "core/DataManager.h"
#include "renderer/JsonUiRenderer.h"
#include "userserviceclient/ApiClient.h"
#include "userserviceclient/AuthService.h"
#include "userserviceclient/TokenManager.h"

#include <QDebug>
#include <QFont>
#include <QGuiApplication>
#include <QQmlContext>
#include <QQmlEngine>

// Статические экземпляры
std::shared_ptr<UsersService::ApiClient> AppCore::s_apiClient;
std::shared_ptr<UsersService::AuthService> AppCore::s_authService;
std::shared_ptr<UsersService::TokenManager> AppCore::s_tokenManager;

AppCore::AppCore(QQmlEngine* engine, QObject* parent) : QObject(parent), m_engine(engine)
{
    qDebug() << "AppCore created";
}

AppCore::~AppCore()
{
    qDebug() << "AppCore destroyed";
}

void AppCore::init()
{
    qDebug() << "AppCore: Initializing...";

    s_apiClient = std::make_shared<UsersService::ApiClient>();
    s_apiClient->setServerUrl("localhost", 8080);

    s_tokenManager = std::make_shared<UsersService::TokenManager>();

    s_authService = std::make_shared<UsersService::AuthService>(s_apiClient);

    // IPC-сервер для refresh токена (дочерние процессы: gantt_editor)
    m_tokenRefreshServer = new TokenRefreshServer(this);
    m_tokenRefreshServer->setAuthService(s_authService.get());
    m_tokenRefreshServer->listen();

    // После успешного логина — обновить refresh-токен в IPC-сервере
    QObject::connect(s_authService.get(),
                     &UsersService::AuthService::loginCompleted,
                     [this](const UsersService::AuthResult& result)
                     {
                         if (result.success)
                         {
                             m_tokenRefreshServer->setCurrentRefreshToken(result.session.refreshToken);
                             if (s_tokenManager)
                             {
                                 s_tokenManager->setTokens(result.session.accessToken, result.session.refreshToken);
                             }
                             qDebug() << "[AppCore] login: currentRefreshToken set, length =" << result.session.refreshToken.length();
                         }
                     });

    // После refresh — обновить currentRefreshToken и TokenManager
    QObject::connect(s_authService.get(),
                     &UsersService::AuthService::tokenRefreshed,
                     [this](const QString& newAccess, const QString& newRefresh)
                     {
                         m_tokenRefreshServer->setCurrentRefreshToken(newRefresh);
                         if (s_tokenManager)
                         {
                             s_tokenManager->setTokens(newAccess, newRefresh);
                         }
                         qDebug() << "[AppCore] token refreshed: access.length =" << newAccess.length() << " refresh.length =" << newRefresh.length();
                     });

    QObject::connect(s_authService.get(), &UsersService::AuthService::tokenRefreshed, m_tokenRefreshServer, &TokenRefreshServer::onTokenRefreshed);
    QObject::connect(s_authService.get(), &UsersService::AuthService::sessionExpired, m_tokenRefreshServer, &TokenRefreshServer::onSessionExpired);

    m_dataManager = new DataManager(this);

    m_renderer = new JsonUiRenderer(m_engine, this);
    m_renderer->setDataManager(m_dataManager);

    if (m_engine)
    {
        m_engine->rootContext()->setContextProperty("renderer", m_renderer);
        qDebug() << "AppCore: renderer set to QML context";
    }

    qDebug() << "AppCore: Initialized with Gateway on localhost:8080";
    qDebug() << "AppCore: DataManager and Renderer created";
}

std::shared_ptr<UsersService::AuthService> AppCore::authService()
{
    return s_authService;
}

std::shared_ptr<UsersService::ApiClient> AppCore::apiClient()
{
    return s_apiClient;
}

std::shared_ptr<UsersService::TokenManager> AppCore::tokenManager()
{
    return s_tokenManager;
}

void AppCore::applyFontSize(int fontSize)
{
    if (!m_engine)
        return;

    QFont defaultFont = QGuiApplication::font();
    defaultFont.setPixelSize(fontSize);
    QGuiApplication::setFont(defaultFont);

    if (m_renderer)
    {
        m_renderer->refreshAllCharts();
        m_renderer->refreshContentHeight();
    }

    qDebug() << "AppCore: Font size applied:" << fontSize;
}
