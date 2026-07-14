#include "avvtn_capture.h"

void AvvtnCapture::aiuiCallback(void *user_data, const IAIUIEvent &event)
{
    AvvtnCapture *self = static_cast<AvvtnCapture *>(user_data);
    try
    {
        switch (event.getEventType())
        {
            // SDK状态
            case AIUIConstant::EVENT_STATE:
            {
                switch (event.getArg1())
                {
                    case AIUIConstant::STATE_IDLE:
                        std::cout << "EVENT_STATE: STATE_IDLE" << std::endl;
                        break;
                    case AIUIConstant::STATE_READY:
                        std::cout << "EVENT_STATE: STATE_READY" << std::endl;
                        break;
                    case AIUIConstant::STATE_WORKING:
                        std::cout << "EVENT_STATE: STATE_WORKING" << std::endl;
                        break;
                }
            }
            break;

            // 唤醒事件
            case AIUIConstant::EVENT_WAKEUP:
            {
                std::cout << "EVENT_WAKEUP: " << event.getInfo() << std::endl;
                aiui_pcm_player_stop();
            }
            break;

            // 休眠事件
            case AIUIConstant::EVENT_SLEEP:
            {
                std::cout << "EVENT_SLEEP: arg1=" << event.getArg1() << std::endl;
            }
            break;

            // VAD事件
            case AIUIConstant::EVENT_VAD:
            {
                switch (event.getArg1())
                {
                    case AIUIConstant::VAD_BOS_TIMEOUT:
                        std::cout << "EVENT_VAD: VAD_BOS_TIMEOUT" << std::endl;
                        break;
                    case AIUIConstant::VAD_BOS:
                        std::cout << "EVENT_VAD: BOS" << std::endl;
                        break;
                    case AIUIConstant::VAD_EOS:
                        std::cout << "EVENT_VAD: EOS" << std::endl;
                        break;
                    case AIUIConstant::VAD_VOL:
                        // cout << "EVENT_VAD: vol=" << event.getArg2() << endl;
                        break;
                }
            }
            break;

            // 结果事件
            case AIUIConstant::EVENT_RESULT:
            {
                Json::Value bizParamJson;
                Json::Reader reader;
                if (!reader.parse(event.getInfo(), bizParamJson, false))
                {
                    std::cout << "parse error! info=" << event.getInfo() << std::endl;
                    break;
                }
                Json::Value &data    = (bizParamJson["data"])[0];
                Json::Value &params  = data["params"];
                Json::Value &content = (data["content"])[0];

                std::string sub = params["sub"].asString();
                std::string sid = event.getData()->getString("sid", "");

                if (sub == "iat")
                {
                    if (sid != self->current_iat_sid_)
                    {
                        std::cout << "**********************************" << std::endl;
                        std::cout << "sid=" << sid << std::endl;
                        self->current_iat_sid_ = sid;

                        // 新的会话，清空之前识别缓存，并且停止播放
                        self->iat_text_buffer_.clear();
                        self->stream_nlp_answer_buffer_.clear();
                        self->aiui_wrapper_.listener_->tts_helper_ptr_->clear();
                        self->intent_cnt_ = 0;
                    }
                }
                else if (sub == "tts")
                {
                    if (sid != self->current_tts_sid_)
                    {
                        std::cout << "**********************************" << std::endl;
                        std::cout << "sid=" << sid << std::endl;
                        self->tts_len_         = 0;
                        self->current_tts_sid_ = sid;
                    }
                }
                int dataLen = 0;
                Json::Value empty;
                std::string cnt_id = content.get("cnt_id", empty).asString();
                // 注意：当buffer里存字符串时也不是以0结尾，当使用C语言时，转成字符串则需要自已在末尾加0
                const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &dataLen);
                // 当前仅解析iat tts nlp
                if (sub == "iat")
                {
                    self->handleAiuiIat(event, bizParamJson);
                }
                else if (sub == "tts")
                {
                    self->handleAiuiTts(event, bizParamJson);
                }
                else if (sub == "nlp")
                {
                    self->handleAiuiStreamNlp(event, bizParamJson);
                }
                else if (sub == "esr_pgs" || sub == "esr_iat")
                {
                    self->handleAiuiEsr(event, bizParamJson);
                }
                else if (sub == "esr_fsa")
                {
                    self->handleAiuiEsrFsa(event, bizParamJson);
                }

                else
                {
                    // 其他结果
                    std::string resultStr = std::string(buffer, dataLen);
                    std::cout << sub << ": " << event.getInfo() << std::endl;
                    std::cout << resultStr << std::endl;
                }
            }
            break;

            // 命令返回事件
            case AIUIConstant::EVENT_CMD_RETURN:
            {
                if (AIUIConstant::CMD_SYNC == event.getArg1())
                {
                    int retCode = event.getArg2();
                    if (AIUIConstant::SUCCESS == retCode)
                    {
                        std::string sid = event.getData()->getString("sid", "");
                        std::cout << "数据同步成功, sid=" << sid << std::endl;
                    }
                    else
                    {
                        std::cout << "数据同步失败, 错误码=" << retCode << std::endl;
                    }
                }
            }
            break;

            // 开始录音事件
            case AIUIConstant::EVENT_START_RECORD:
            {
                std::cout << "EVENT_START_RECORD" << std::endl;
            }
            break;

            // 停止录音事件
            case AIUIConstant::EVENT_STOP_RECORD:
            {
                std::cout << "EVENT_STOP_RECORD" << std::endl;
            }
            break;

            // 出错事件
            case AIUIConstant::EVENT_ERROR:
            {
                std::cout << "EVENT_ERROR: error=" << event.getArg1() << ", des=" << event.getInfo() << std::endl;
            }
            break;

            // 连接到服务器
            case AIUIConstant::EVENT_CONNECTED_TO_SERVER:
            {
                std::string uid = event.getData()->getString("uid", "");
                std::cout << "EVENT_CONNECTED_TO_SERVER, uid=" << uid << std::endl;
            }
            break;

            // 与服务器断开连接
            case AIUIConstant::EVENT_SERVER_DISCONNECTED:
            {
                std::cout << "EVENT_SERVER_DISCONNECTED" << std::endl;
            }
            break;

            default:
                break;
        }
    }
    catch (std::exception &e)
    {
        std::cout << "Exception in callback: " << e.what() << std::endl;
    }
    return;
}

void AvvtnCapture::handleAiuiIat(const IAIUIEvent &event, const Json::Value &bizParamJson)
{
    // 提取数据
    Json::Value empty;
    Json::Value &data    = (const_cast<Json::Value &>(bizParamJson)["data"])[0];
    Json::Value &content = (data["content"])[0];
    std::string cnt_id   = content.get("cnt_id", empty).asString();

    int len            = 0;
    const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &len);

    // 语音识别结果
    std::string resultStr = std::string(buffer, len);    // 注意：这里不能用string resultStr = buffer，因为buffer不一定以0结尾
    Json::Value resultJson;
    Json::Reader reader;
    if (reader.parse(resultStr, resultJson, false))
    {
        Json::Value textJson = resultJson["text"];
        bool isWpgs          = false;
        if (textJson.isMember("pgs"))
        {
            isWpgs = true;
        }

        if (isWpgs)
        {
            iat_text_buffer_ = IatResultUtil::parsePgsIatText(textJson);
        }
        else
        {
            // 结果拼接起来
            iat_text_buffer_.append(IatResultUtil::parseIatResult(textJson));
        }

        // 是否是该次会话最后一个识别结果
        bool isLast = textJson["ls"].asBool();
        if (isLast)
        {
            std::cout << "iat: " << iat_text_buffer_ << std::endl;
#if 0
            // 保存IAT最终结果和sid到本地文件
            if (!iat_text_buffer_.empty() && !current_iat_sid_.empty())
            {
                // 使用静态局部变量，第一次调用时打开文件（追加模式）
                static FILE *iat_result_file = nullptr;
                if (iat_result_file == nullptr)
                {
                    iat_result_file = fopen("./iat_result.log", "a");
                    if (iat_result_file == nullptr)
                    {
                        std::cerr << "Failed to open iat_result.txt file" << std::endl;
                    }
                }
                
                if (iat_result_file != nullptr)
                {
                    fprintf(iat_result_file, "%s %s\n", iat_text_buffer_.c_str(), current_iat_sid_.c_str());
                    fflush(iat_result_file);  // 立即刷新到文件
                }
            }
#endif
            iat_text_buffer_.clear();
        }
    }
}

void AvvtnCapture::handleAiuiTts(const IAIUIEvent &event, const Json::Value &bizParamJson)
{
    // 提取数据
    Json::Value empty;
    Json::Value &data    = (const_cast<Json::Value &>(bizParamJson)["data"])[0];
    Json::Value &content = (data["content"])[0];
    std::string cnt_id   = content.get("cnt_id", empty).asString();

    int len            = 0;
    const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &len);

    // 语音合成结果，返回url或者pcm音频
    Json::Value &&isUrl = content.get("url", empty);
    if (isUrl.asString() == "1")
    {
        // 云端返回的是url链接，可以用播放器播放
        std::cout << "tts_url=" << std::string(buffer, len) << std::endl;
    }
    else
    {
        // 云端返回的是pcm音频，分成一块块流式返回
        int progress    = 0;
        int dts         = content["dts"].asInt();
        std::string tag = event.getData()->getString("tag", "");
        if (tag.find("stream_nlp_tts") == 0)
        {
            // 流式语义应答的合成
            aiui_wrapper_.listener_->tts_helper_ptr_->onOriginTtsData(tag, const_cast<Json::Value &>(bizParamJson), buffer, len);
        }
        else
        {
            // 只有碰到开始块和(特殊情况:合成字符比较少时只有一包tts，dts = 2)，开启播放器
            if (dts == AIUIConstant::DTS_BLOCK_FIRST || dts == AIUIConstant::DTS_ONE_BLOCK || (dts == AIUIConstant::DTS_BLOCK_LAST && 0 == tts_len_))
            {

                if (aiui_pcm_player_get_state() != PCM_PLAYER_STATE_STARTED)
                {
                    int ret = aiui_pcm_player_start();
                }
            }

            tts_len_ += len;
            aiui_pcm_player_write(0, buffer, len, dts, progress);
        }
        // 若要保存合成音频，请打开以下开关
#if 1
        static FILE *tts_file = nullptr;
        if (tts_file == nullptr)
        {
            tts_file = fopen("./tts.pcm", "wb");
        }
        if (len > 0)
        {
            fwrite(buffer, 1, len, tts_file);
        }

#endif
    }
}

void AvvtnCapture::handleAiuiStreamNlp(const IAIUIEvent &event, const Json::Value &bizParamJson)
{
    // 提取数据
    Json::Value empty;
    Json::Value &data    = (const_cast<Json::Value &>(bizParamJson)["data"])[0];
    Json::Value &content = (data["content"])[0];
    std::string cnt_id   = content.get("cnt_id", empty).asString();

    int len            = 0;
    const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &len);

    // 语义理解结果
    std::string resultStr = std::string(buffer, len);

    Json::Value resultJson;
    Json::Reader reader;
    if (reader.parse(resultStr, resultJson, false))
    {

        if (resultJson.isMember("nlp"))
        {
            // AIUI v2的语义结果
            Json::Value nlpJson = resultJson["nlp"];
            std::string text    = nlpJson["text"].asString();

            // 大模型语义结果
            // 流式nlp结果里面有seq和status字段
            int seq    = nlpJson["seq"].asInt();
            int status = nlpJson["status"].asInt();

            if (status == 0)
            {
                stream_nlp_index_ = 0;
            }
            if (status == 2 && seq == 0)
            {
                stream_nlp_index_ = 0;
            }
            /* 多意图取最后一次问题的结果进行tts合成 */
            if (intent_cnt_ > 1)
            {
                int currentIntentIndex = 0;
                Json::Value metaNlpJson;
                Json::Value textJson = resultJson["cbm_meta"].get("text", metaNlpJson);
                if (reader.parse(textJson.asString(), metaNlpJson, false))
                {
                    currentIntentIndex = metaNlpJson["nlp"]["intent"].asInt();
                    if ((intent_cnt_ - 1) != currentIntentIndex)
                    {
                        std::cout << "ignore nlp:" << resultStr << std::endl;
                        return;
                    }
                }
                else
                {
                    std::cout << "ignore nlp:" << resultStr << std::endl;
                    return;
                }
            }

#ifndef USE_POST_SEMANTIC_TTS
            // 如果使用应用的语义后合成不需要在调用下面的函数否则tts的播报会重复
            aiui_wrapper_.listener_->tts_helper_ptr_->addText(text, stream_nlp_index_++, status);
#endif

            std::cout << "seq=" << seq << ", status=" << status << ", answer（应答语）: " << text << std::endl;

            if (status == 2)
            {
                stream_nlp_answer_buffer_.clear();
            }
        }
        else
        {
            // 无效结果，把原始结果打印出来
            std::cout << "----------------------------------" << std::endl;
            std::cout << "nlp: " << resultStr << std::endl;
        }
    }
}

void AvvtnCapture::handleAiuiEsr(const IAIUIEvent &event, const Json::Value &bizParamJson)
{
    // 提取数据
    Json::Value empty;
    Json::Value &data    = (const_cast<Json::Value &>(bizParamJson)["data"])[0];
    Json::Value &params  = data["params"];
    Json::Value &content = (data["content"])[0];
    std::string sub      = params["sub"].asString();
    std::string cnt_id   = content.get("cnt_id", empty).asString();

    int len            = 0;
    const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &len);

    // ESR识别结果
    std::string resultStr = std::string(buffer, len);
    Json::Value resultJson;
    Json::Reader reader;
    if (reader.parse(resultStr, resultJson, false))
    {
        if (resultJson.isMember("text"))
        {
            Json::Value textJson = resultJson["text"];

            if (sub == "esr_pgs")
            {
                // 进度数据，格式: {"text":{"content":"你"}}
                if (textJson.isMember("content"))
                {
                    std::string esr_content = textJson["content"].asString();
                    std::cout << "esr_pgs: " << esr_content << std::endl;
                }
            }
            else if (sub == "esr_iat")
            {
                // 中间结果，格式: {"text":{"bg":"-1","ed":"-1","ismandarin":"true","mode":"wfst","sc":"7752","ws":[...]}}
                if (textJson.isMember("ws"))
                {
                    std::string esr_text;
                    Json::Value wordsArray = textJson["ws"];
                    for (int i = 0; i < wordsArray.size(); i++)
                    {
                        if (wordsArray[i].isMember("w"))
                        {
                            std::string w = wordsArray[i]["w"].asString();
                            esr_text.append(w);
                        }
                    }
                    std::cout << "esr_iat: " << esr_text << std::endl;
                }
            }
        }
        else
        {
            // 无效结果，打印原始数据
            std::cout << "esr (" << sub << "): " << resultStr << std::endl;
        }
    }
    else
    {
        std::cout << "esr parse error! sub=" << sub << ", resultStr=" << resultStr << std::endl;
    }
}

void AvvtnCapture::handleAiuiEsrFsa(const IAIUIEvent &event, const Json::Value &bizParamJson)
{
    // 提取数据
    Json::Value empty;
    Json::Value &data    = (const_cast<Json::Value &>(bizParamJson)["data"])[0];
    Json::Value &content = (data["content"])[0];
    std::string cnt_id   = content.get("cnt_id", empty).asString();

    int len            = 0;
    const char *buffer = event.getData()->getBinary(cnt_id.c_str(), &len);

    // 只打印信息，不解析
    std::string resultStr = std::string(buffer, len);
    std::cout << "esr_fsa: " << resultStr << std::endl;
}