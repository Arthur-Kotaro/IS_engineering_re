#include "WidgetBridge.h"

#include "core/DataManager.h"
#include "renderer/JsonUiRenderer.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDebug>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QProcess>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSet>
#include <QUrl>

WidgetBridge::WidgetBridge(QObject* parent) : QObject(parent), m_networkManager(new QNetworkAccessManager(this))
{
    qDebug() << "WidgetBridge initialized";
    connect(m_networkManager, &QNetworkAccessManager::finished, this, &WidgetBridge::onNetworkReplyFinished);
}

WidgetBridge::~WidgetBridge() {}

void WidgetBridge::setDataManager(DataManager* dataManager)
{
    if (m_dataManager != dataManager)
    {
        m_dataManager = dataManager;
        m_currentToken.clear();
        if (m_dataManager)
        {
            m_dataManager->setParameter("__access_token__", m_currentToken);
        }
    }
}

void WidgetBridge::setRenderer(JsonUiRenderer* renderer)
{
    if (m_renderer != renderer)
    {
        m_renderer = renderer;
        if (m_renderer && m_dataManager)
        {
            m_renderer->setDataManager(m_dataManager);
        }
    }
}

void WidgetBridge::loadInterface(const QString& jsonPath)
{
    QFile file(jsonPath);
    if (!file.open(QIODevice::ReadOnly))
    {
        emit interfaceError("Cannot open file: " + jsonPath);
        return;
    }

    QByteArray data = file.readAll();
    file.close();
    loadInterfaceFromJson(QString::fromUtf8(data));
}

void WidgetBridge::loadInterfaceFromJson(const QString& jsonString)
{
    QJsonParseError parseError;
    QJsonDocument doc = QJsonDocument::fromJson(jsonString.toUtf8(), &parseError);

    if (parseError.error != QJsonParseError::NoError)
    {
        emit interfaceError("JSON parse error: " + parseError.errorString());
        return;
    }

    if (!doc.isObject())
    {
        emit interfaceError("JSON must be object");
        return;
    }

    m_currentInterface = doc.object();

    QQuickItem* container = nullptr;
    auto windows = QGuiApplication::topLevelWindows();
    for (auto window : windows)
    {
        if (auto quickWindow = qobject_cast<QQuickWindow*>(window))
        {
            container = quickWindow->findChild<QQuickItem*>("interfaceContainer");
            if (container)
            {
                break;
            }
        }
    }

    if (!container)
    {
        emit interfaceError("Cannot find interfaceContainer");
        return;
    }

    for (auto child : container->childItems())
    {
        child->deleteLater();
    }

    if (m_renderer)
    {
        m_renderer->render(m_currentInterface, container);
        QString title = m_currentInterface["title"].toString("Интерфейс");
        emit interfaceLoaded(title);
    }
    else
    {
        emit interfaceError("Renderer not set");
    }
}

void WidgetBridge::requestWidgetData(const QString& widgetId, const QJsonObject& spec)
{
    if (!m_dataManager)
    {
        qWarning() << "WidgetBridge: No DataManager";
        return;
    }
    m_dataManager->requestData(widgetId, spec);
}

void WidgetBridge::sendWidgetInput(const QString& widgetId, const QJsonObject& input)
{
    if (!m_dataManager)
    {
        emit widgetInputSent(widgetId, false, "No DataManager");
        return;
    }

    if (input.contains("paramName"))
    {
        QString name = input["paramName"].toString();
        QJsonValue val = input["value"];
        QString strVal;

        if (val.isArray())
        {
            QJsonDocument doc(val.toArray());
            strVal = QString::fromUtf8(doc.toJson(QJsonDocument::Compact));
        }
        else
        {
            strVal = val.toVariant().toString();
        }

        m_dataManager->setParameter(name, strVal);
        emit widgetInputSent(widgetId, true, "Saved");
    }
    else
    {
        emit widgetInputSent(widgetId, false, "Missing param");
    }
}

void WidgetBridge::setParameter(const QString& name, const QString& value)
{
    if (m_dataManager)
    {
        m_dataManager->setParameter(name, value);
    }
}

void WidgetBridge::setParameters(const QJsonObject& params)
{
    for (auto it = params.begin(); it != params.end(); ++it)
    {
        setParameter(it.key(), it.value().toString());
    }
}

void WidgetBridge::refreshWidget(const QString& widgetId)
{
    Q_UNUSED(widgetId);
    if (m_renderer)
    {
        m_renderer->refreshAllCharts();
    }
}

void WidgetBridge::refreshAllWidgets()
{
    if (m_renderer)
    {
        m_renderer->refreshAllCharts();
    }
}

// ============================================================
// HTTP-запросы с поддержкой refresh токена (через IPC callback)
// ============================================================

void WidgetBridge::executeRequest(const PendingRequest& req)
{
    QNetworkRequest request;
    request.setUrl(QUrl(req.url));
    request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    if (!m_currentToken.isEmpty())
    {
        request.setRawHeader("Authorization", ("Bearer " + m_currentToken).toUtf8());
    }

    QNetworkReply* reply = nullptr;
    if (req.method == "GET")
    {
        reply = m_networkManager->get(request);
    }
    else if (req.method == "POST")
    {
        reply = m_networkManager->post(request, req.body);
    }
    else if (req.method == "PUT")
    {
        reply = m_networkManager->put(request, req.body);
    }
    else if (req.method == "DELETE")
    {
        reply = m_networkManager->deleteResource(request);
    }
    else
    {
        emit httpResponse(req.callbackId, 0, "Unknown method");
        return;
    }

    if (reply)
    {
        m_pendingRequests[reply] = req;
    }
    else
    {
        emit httpResponse(req.callbackId, 0, "Failed to send request");
    }
}

void WidgetBridge::enqueueAfterRefresh(const PendingRequest& req)
{
    m_pendingAfterRefresh.append(req);
    qDebug() << "WidgetBridge: request queued after refresh, queue size =" << m_pendingAfterRefresh.size();
}

void WidgetBridge::onTokenRefreshed(const QString& newAccessToken)
{
    qDebug() << "WidgetBridge: token refreshed, resuming queue (size =" << m_pendingAfterRefresh.size() << ")";
    m_currentToken = newAccessToken;
    if (m_dataManager)
    {
        m_dataManager->setParameter("__access_token__", newAccessToken);
    }
    m_refreshing = false;
    QList<PendingRequest> queue = m_pendingAfterRefresh;
    m_pendingAfterRefresh.clear();
    for (const auto& req : queue)
    {
        executeRequest(req);
    }
}

void WidgetBridge::onTokenRefreshFailed()
{
    qDebug() << "WidgetBridge: token refresh failed, clearing queue";
    m_refreshing = false;
    QList<PendingRequest> queue = m_pendingAfterRefresh;
    m_pendingAfterRefresh.clear();
    for (const auto& req : queue)
    {
        emit httpResponse(req.callbackId, 401, "{\"detail\":\"Session expired\"}");
    }
}

void WidgetBridge::httpRequest(const QString& url, const QString& method, const QString& token, const QString& body, const QString& callbackId)
{
    qDebug() << "WidgetBridge: httpRequest" << method << url << "callbackId:" << callbackId;

    PendingRequest req;
    req.url = url;
    req.method = method;
    req.body = body.toUtf8();
    req.callbackId = callbackId;
    req.isWorkflow = false;

    if (!token.isEmpty())
    {
        m_currentToken = token;
    }

    if (m_refreshing)
    {
        enqueueAfterRefresh(req);
        return;
    }
    executeRequest(req);
}

void WidgetBridge::onNetworkReplyFinished(QNetworkReply* reply)
{
    if (!reply)
    {
        return;
    }

    PendingRequest req = m_pendingRequests.value(reply);
    m_pendingRequests.remove(reply);

    int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    QByteArray data = reply->readAll();

    qDebug() << "WidgetBridge: onNetworkReplyFinished - callbackId:" << req.callbackId << "status:" << status << "isWorkflow:" << req.isWorkflow;

    // 401 Token expired → refresh
    if (status == 401)
    {
        QJsonDocument errDoc = QJsonDocument::fromJson(data);
        QString detail = errDoc.object().value("detail").toString();
        qDebug() << "WidgetBridge: 401 detail =" << detail;

        if (detail == "Token expired" && m_onTokenExpired)
        {
            bool refreshRequested = m_onTokenExpired();
            if (refreshRequested)
            {
                enqueueAfterRefresh(req);
                m_refreshing = true;
                reply->deleteLater();
                return;
            }
        }
    }

    if (req.isWorkflow)
    {
        if (status == 200)
        {
            QJsonParseError parseError;
            QJsonDocument doc = QJsonDocument::fromJson(data, &parseError);
            if (parseError.error == QJsonParseError::NoError && doc.isObject())
            {
                emit workflowEventCompleted(doc.object());
            }
            else
            {
                qWarning() << "WidgetBridge: workflow response parse error";
                emit httpResponse(req.callbackId, status, QString::fromUtf8(data));
            }
        }
        else
        {
            emit httpResponse(req.callbackId, status, QString::fromUtf8(data));
        }
    }
    else
    {
        emit httpResponse(req.callbackId, status, QString::fromUtf8(data));
    }

    reply->deleteLater();
}

void WidgetBridge::renderPage(const QJsonObject& uiData, QQuickItem* container)
{
    if (m_renderer && container)
    {
        m_renderer->render(uiData, container);
    }
    else
    {
        qWarning() << "WidgetBridge: Cannot render - renderer or container is null";
    }
}

QJsonObject WidgetBridge::normalizeArrayValues(const QJsonObject& body)
{
    QJsonObject normalizedBody;
    for (auto it = body.begin(); it != body.end(); ++it)
    {
        QString key = it.key();
        QJsonValue val = it.value();
        if (val.isString())
        {
            QString s = val.toString().trimmed();
            if (s.startsWith("[") && s.endsWith("]"))
            {
                QJsonParseError err;
                QJsonDocument doc = QJsonDocument::fromJson(s.toUtf8(), &err);
                if (err.error == QJsonParseError::NoError && doc.isArray())
                {
                    QJsonArray arr = doc.array();
                    QJsonArray normalized;
                    for (const QJsonValue& v : arr)
                    {
                        if (v.isString())
                        {
                            bool ok = false;
                            int n = v.toString().toInt(&ok);
                            if (ok)
                            {
                                normalized.append(n);
                            }
                            else
                            {
                                normalized.append(v);
                            }
                        }
                        else
                        {
                            normalized.append(v);
                        }
                    }
                    normalizedBody[key] = normalized;
                    continue;
                }
            }
        }
        normalizedBody[key] = val;
    }
    return normalizedBody;
}

void WidgetBridge::sendWorkflowEvent(const QString& widgetId, const QString& eventType, const QJsonObject& data)
{
    qDebug() << "WidgetBridge: sendWorkflowEvent widget=" << widgetId << "type=" << eventType;

    if (m_currentSessionId.isEmpty())
    {
        qWarning() << "WidgetBridge: no current session id - cannot send workflow event";
        emit widgetInputSent(widgetId, false, "No session id");
        return;
    }

    QJsonObject normalizedData = normalizeArrayValues(data);

    QJsonObject payload;
    payload["session_id"] = m_currentSessionId;
    payload["widget_id"] = widgetId;
    payload["event_type"] = eventType;
    payload["data"] = normalizedData;

    PendingRequest req;
    req.url = "http://localhost:8080/workflow/event";
    req.method = "POST";
    req.body = QJsonDocument(payload).toJson();
    req.callbackId = "wf_" + widgetId + "_" + QString::number(QDateTime::currentMSecsSinceEpoch());
    req.isWorkflow = true;

    if (m_refreshing)
    {
        enqueueAfterRefresh(req);
        return;
    }
    executeRequest(req);
}

QString WidgetBridge::getParameter(const QString& name) const
{
    if (!m_dataManager)
    {
        return QString();
    }
    return m_dataManager->getParameter(name);
}

void WidgetBridge::submitForm(const QString& endpoint, const QString& method, const QJsonObject& body, const QString& callbackId)
{
    if (!m_dataManager)
    {
        emit httpResponse(callbackId, 0, "No DataManager");
        return;
    }

    QString url = endpoint;
    if (!url.startsWith("http"))
    {
        url = "http://localhost:8080" + url;
    }

    QString token = m_dataManager->getParameter("__access_token__");
    if (!token.isEmpty())
    {
        m_currentToken = token;
    }

    QJsonObject normalizedBody = normalizeArrayValues(body);
    QByteArray payload = QJsonDocument(normalizedBody).toJson();

    PendingRequest req;
    req.url = url;
    req.method = method;
    req.body = payload;
    req.callbackId = callbackId;
    req.isWorkflow = false;

    if (m_refreshing)
    {
        enqueueAfterRefresh(req);
        return;
    }
    executeRequest(req);
}

void WidgetBridge::setAccessToken(const QString& token)
{
    m_currentToken = token;
    if (m_dataManager)
    {
        m_dataManager->setParameter("__access_token__", token);
    }
}

void WidgetBridge::setCurrentSessionId(const QString& sessionId)
{
    m_currentSessionId = sessionId;
}

void WidgetBridge::clearParameters()
{
    if (m_dataManager)
    {
        m_dataManager->clearParameters();
    }
}

void WidgetBridge::openGanttEditor(int projectId, bool isReadOnly)
{
    qDebug() << "WidgetBridge: openGanttEditor projectId=" << projectId << "readonly=" << isReadOnly;
    emit ganttEditorRequested(projectId, isReadOnly);
}

void WidgetBridge::launchGanttEditor(int projectId, bool isReadOnly)
{
    qDebug() << "WidgetBridge::launchGanttEditor: projectId=" << projectId << "readOnly=" << isReadOnly;

    QString appDir = QCoreApplication::applicationDirPath();
    QStringList candidates;
#ifdef Q_OS_WIN
    candidates << appDir + "/gantt_editor.exe" << appDir + "/gantt_editor/gantt_editor.exe" << appDir + "/../gantt_editor/gantt_editor.exe";
#else
    candidates << appDir + "/gantt_editor" << appDir + "/gantt_editor/gantt_editor" << appDir + "/../gantt_editor/gantt_editor";
#endif

    QString program;
    for (const QString& c : candidates)
    {
        QFileInfo fi(c);
        if (fi.exists() && fi.isFile() && fi.isExecutable())
        {
            program = c;
            break;
        }
    }
    if (program.isEmpty())
    {
        qWarning() << "gantt_editor not found. Tried:" << candidates;
        emit interfaceError("Не найден исполняемый файл gantt_editor");
        return;
    }

    QStringList arguments;
    arguments << "--mode=master"
              << "--project-id=" + QString::number(projectId);
    if (isReadOnly)
        arguments << "--read-only";

    if (!m_currentToken.isEmpty())
    {
        QString tokenFile = QString("/tmp/gantt_token_master_%1_%2.txt").arg(projectId).arg(QDateTime::currentMSecsSinceEpoch());
        QFile f(tokenFile);
        if (f.open(QIODevice::WriteOnly))
        {
            f.write(m_currentToken.toUtf8());
            f.close();
            arguments << "--token-file=" + tokenFile;
        }
    }

    bool ok = QProcess::startDetached(program, arguments);
    qDebug() << "gantt_editor launched:" << ok << "program:" << program << "args:" << arguments;
}

int WidgetBridge::extractUserIdFromToken() const
{
    if (m_currentToken.isEmpty())
        return 0;
    QStringList parts = m_currentToken.split('.');
    if (parts.size() != 3)
        return 0;

    QByteArray payloadB64 = parts[1].toUtf8();
    payloadB64.replace('-', '+').replace('_', '/');
    while (payloadB64.size() % 4)
        payloadB64.append('=');

    QByteArray payload = QByteArray::fromBase64(payloadB64);
    QJsonParseError err;
    QJsonDocument doc = QJsonDocument::fromJson(payload, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject())
        return 0;

    return doc.object().value("user_id").toInt(0);
}

void WidgetBridge::loadProjectList(const QString& callbackId)
{
    int userId = extractUserIdFromToken();
    if (userId == 0)
    {
        emit projectListLoaded(callbackId, QJsonArray(), QJsonArray());
        return;
    }

    const QString baseUrl = "http://localhost:8001/api/v1/projects/list-with-access";

    QNetworkAccessManager* localNam = new QNetworkAccessManager(this);

    auto makeRequest = [this, localNam, userId](const QString& url) -> QNetworkReply*
    {
        QNetworkRequest req{QUrl(url)};
        if (!m_currentToken.isEmpty())
            req.setRawHeader("Authorization", ("Bearer " + m_currentToken).toUtf8());
        req.setRawHeader("X-User-ID", QByteArray::number(userId));
        return localNam->get(req);
    };

    QNetworkReply* replyEdit = makeRequest(baseUrl + "?permission=edit_mastergraphic");

    connect(replyEdit,
            &QNetworkReply::finished,
            this,
            [this, localNam, replyEdit, baseUrl, callbackId]()
            {
                QByteArray replyEditData = replyEdit->readAll();
                int userId = extractUserIdFromToken();

                QJsonArray editable;
                if (replyEdit->error() == QNetworkReply::NoError)
                {
                    QJsonDocument doc = QJsonDocument::fromJson(replyEditData);
                    if (doc.isArray())
                        editable = doc.array();
                }
                replyEdit->deleteLater();

                QNetworkRequest req2{QUrl(baseUrl + "?permission=view_project")};
                if (!m_currentToken.isEmpty())
                    req2.setRawHeader("Authorization", ("Bearer " + m_currentToken).toUtf8());
                req2.setRawHeader("X-User-ID", QByteArray::number(userId));

                QNetworkReply* replyView = localNam->get(req2);
                connect(replyView,
                        &QNetworkReply::finished,
                        this,
                        [this, localNam, replyView, editable, callbackId]()
                        {
                            QByteArray replyViewData = replyView->readAll();

                            QJsonArray all;
                            if (replyView->error() == QNetworkReply::NoError)
                            {
                                QJsonDocument doc = QJsonDocument::fromJson(replyViewData);
                                if (doc.isArray())
                                    all = doc.array();
                            }

                            QSet<int> editIds;
                            for (const auto& v : editable)
                                editIds.insert(v.toObject().value("project_id").toInt());

                            QJsonArray viewable;
                            for (const auto& v : all)
                            {
                                if (!editIds.contains(v.toObject().value("project_id").toInt()))
                                    viewable.append(v);
                            }

                            emit projectListLoaded(callbackId, editable, viewable);

                            replyView->deleteLater();
                            localNam->deleteLater();
                        });
            });
}
