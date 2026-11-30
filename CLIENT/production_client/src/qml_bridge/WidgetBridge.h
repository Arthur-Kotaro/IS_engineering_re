#ifndef WIDGETBRIDGE_H
#define WIDGETBRIDGE_H

#include <QJsonArray>
#include <QJsonObject>
#include <QMap>
#include <QObject>
#include <QQuickItem>
#include <QString>
#include <functional>

class QNetworkAccessManager;
class QNetworkReply;
class DataManager;
class JsonUiRenderer;

class WidgetBridge : public QObject
{
    Q_OBJECT

  public:
    explicit WidgetBridge(QObject *parent = nullptr);
    ~WidgetBridge();

    DataManager *dataManager() const { return m_dataManager; }
    JsonUiRenderer *renderer() const { return m_renderer; }

    // Callback для refresh токена. Устанавливается из AppCore.
    // Возвращает true, если refresh запрошен (запрос будет повторён
    // после tokenRefreshed / setAccessToken).
    using TokenExpiredHandler = std::function<bool()>;
    void setOnTokenExpired(TokenExpiredHandler handler) { m_onTokenExpired = std::move(handler); }

    // Вызывается из AppCore при успешном refresh — повторяет очередь.
    void onTokenRefreshed(const QString& newAccessToken);

    // Вызывается из AppCore при неудачном refresh — очищает очередь.
    void onTokenRefreshFailed();

  public slots:
    void setDataManager(DataManager *dataManager);
    void setRenderer(JsonUiRenderer *renderer);

    void loadInterface(const QString &jsonPath);
    void loadInterfaceFromJson(const QString &jsonString);

    void requestWidgetData(const QString &widgetId, const QJsonObject &spec);
    void sendWidgetInput(const QString &widgetId, const QJsonObject &input);

    void setParameter(const QString &name, const QString &value);
    void setParameters(const QJsonObject &params);

    void refreshWidget(const QString &widgetId);
    void refreshAllWidgets();

    void httpRequest(const QString &url, const QString &method, const QString &token,
                     const QString &body, const QString &callbackId);

    Q_INVOKABLE void renderPage(const QJsonObject &uiData, QQuickItem *container);

    Q_INVOKABLE void setAccessToken(const QString &token);
    Q_INVOKABLE QString getParameter(const QString &name) const;
    Q_INVOKABLE void submitForm(const QString &endpoint, const QString &method,
                                const QJsonObject &body, const QString &callbackId);

    Q_INVOKABLE void setCurrentSessionId(const QString &sessionId);
    Q_INVOKABLE QString currentSessionId() const { return m_currentSessionId; }
    Q_INVOKABLE void clearParameters();

    Q_INVOKABLE void sendWorkflowEvent(const QString &widgetId, const QString &eventType,
                                       const QJsonObject &data);

    Q_INVOKABLE void openGanttEditor(int projectId, bool isReadOnly);
    Q_INVOKABLE void launchGanttEditor(int projectId, bool isReadOnly);
    Q_INVOKABLE void loadProjectList(const QString &callbackId);

  signals:
    void interfaceLoaded(const QString &title);
    void interfaceError(const QString &error);
    void widgetInputSent(const QString &widgetId, bool success, const QString &message);
    void httpResponse(const QString &callbackId, int status, const QString &data);
    void workflowEventCompleted(const QJsonObject &response);
    void ganttEditorRequested(int projectId, bool isReadOnly);
    void projectListLoaded(const QString &callbackId, const QJsonArray &editable, const QJsonArray &viewable);

  private slots:
    void onNetworkReplyFinished(QNetworkReply *reply);

  private:
    struct PendingRequest {
        QString url;
        QString method;
        QByteArray body;
        QString callbackId;
        bool isWorkflow = false;
    };

    QJsonObject normalizeArrayValues(const QJsonObject &body);
    int extractUserIdFromToken() const;

    void executeRequest(const PendingRequest &req);
    void enqueueAfterRefresh(const PendingRequest &req);

    QNetworkAccessManager *m_networkManager = nullptr;
    DataManager *m_dataManager = nullptr;
    JsonUiRenderer *m_renderer = nullptr;
    QJsonObject m_currentInterface;
    QMap<QNetworkReply *, PendingRequest> m_pendingRequests;
    QString m_currentToken;
    QString m_currentSessionId;

    TokenExpiredHandler m_onTokenExpired;
    bool m_refreshing = false;
    QList<PendingRequest> m_pendingAfterRefresh;
};

#endif // WIDGETBRIDGE_H
