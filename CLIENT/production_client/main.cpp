#include "ActivityCoordinator.h"
#include "src/core/AppCore.h"
#include "src/core/ConfigManager.h"
#include "src/qml_bridge/AuthBridge.h"
#include "src/qml_bridge/MainWindowBridge.h"
#include "src/qml_bridge/NotificationBridge.h"
#include "src/qml_bridge/WidgetBridge.h"
#include "src/renderer/JsonUiRenderer.h"
#include "userserviceclient/AuthService.h"

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFont>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>

int main(int argc, char* argv[])
{
    QGuiApplication app(argc, argv);
    app.setOrganizationName("Engineering");
    app.setApplicationName("EngineeringRE");

    QQuickStyle::setStyle("Basic");

    ConfigManager* config = ConfigManager::instance();

    QFont defaultFont = app.font();
    defaultFont.setPixelSize(config->fontSize());
    app.setFont(defaultFont);

    QQmlApplicationEngine engine;

    qmlRegisterType<WidgetBridge>("ProductionClient", 1, 0, "WidgetBridge");

    AppCore core(&engine);
    core.init();

    auto authService = AppCore::authService();

    AuthBridge authBridge(authService);
    MainWindowBridge mainWindowBridge(authService);
    NotificationBridge notificationBridge;
    WidgetBridge widgetBridge;

    widgetBridge.setDataManager(core.dataManager());
    widgetBridge.setRenderer(core.renderer());

    // Связка WidgetBridge ↔ refresh (через AuthService)
    widgetBridge.setOnTokenExpired([authService]() { return authService->requestRefresh(); });
    QObject::connect(authService.get(), &UsersService::AuthService::tokenRefreshed, &widgetBridge, &WidgetBridge::onTokenRefreshed);
    QObject::connect(authService.get(), &UsersService::AuthService::sessionExpired, &widgetBridge, &WidgetBridge::onTokenRefreshFailed);

    // ActivityCoordinator: сценарий 2 (30 мин неактивности)
    auto* activityCoordinator = new ActivityCoordinator(&app);
    activityCoordinator->setTimeoutMinutes(30);
    if (!activityCoordinator->listen())
    {
        qWarning() << "[main] ActivityCoordinator: listen failed (возможно, уже запущен)";
    }

    qmlRegisterType(QUrl("qrc:/ProductionClient/qml/widgets/SearchableListSingle.qml"), "BaseWidgets", 1, 0, "SearchableListSingle");
    qmlRegisterType(QUrl("qrc:/ProductionClient/qml/widgets/SearchableListMulti.qml"), "BaseWidgets", 1, 0, "SearchableListMulti");
    qmlRegisterType(QUrl("qrc:/ProductionClient/qml/widgets/SearchableSelect.qml"), "BaseWidgets", 1, 0, "SearchableSelect");

    qmlRegisterType(QUrl("qrc:/ProductionClient/qml/dialogs/ValidationErrorDialog.qml"), "Dialogs", 1, 0, "ValidationErrorDialog");

    engine.rootContext()->setContextProperty("appCore", &core);
    engine.rootContext()->setContextProperty("authBridge", &authBridge);
    engine.rootContext()->setContextProperty("mainWindowBridge", &mainWindowBridge);
    engine.rootContext()->setContextProperty("notificationBridge", &notificationBridge);
    engine.rootContext()->setContextProperty("widgetBridge", &widgetBridge);
    engine.rootContext()->setContextProperty("activityCoordinator", activityCoordinator);
    engine.rootContext()->setContextProperty("renderer", core.renderer());
    engine.rootContext()->setContextProperty("configManager", config);

    // При timeout — logout + AuthWindow (сигнал в QML)
    QObject::connect(activityCoordinator,
                     &ActivityCoordinator::sessionTimeout,
                     &app,
                     [&app, authService, &engine]()
                     {
                         qWarning() << "[main] session timeout (30 min inactivity) — logout";
                         authService->logout();
                         // QML: main.qml слушает activityCoordinator.sessionTimeout? Нет — сигнал C++.
                         // Проще: emit сигнал в root context — main.qml через Connections на activityCoordinator.
                         // QML: Connections { target: activityCoordinator; function onSessionTimeout() { ... } }
                         // (сигнал уже проброшен как context property)
                     });

    QString qmlPath = QCoreApplication::applicationDirPath() + "/qml/main.qml";
    if (!QFile::exists(qmlPath))
        qmlPath = QDir::currentPath() + "/qml/main.qml";
    if (!QFile::exists(qmlPath))
        qmlPath = QString("%1/../production_client/qml/main.qml").arg(QCoreApplication::applicationDirPath());

    qDebug() << "Loading QML from:" << qmlPath;
    engine.load(QUrl::fromLocalFile(qmlPath));

    return app.exec();
}
