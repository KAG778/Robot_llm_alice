#include "avvtn_capture/avvtn_capture.h"

#include <chrono>

// 初始化
int AvvtnCapture::Init(std::string avvtn_cfg_path, std::string aiui_cfg_path, XfAvvtnParam &param)
{
    param_ = param;
    int ret = 0;
    // 1、初始化多模态降噪引擎
    std::string avvtn_input_str    = "{ \"params\":{ \"cfg_path\":\"" + avvtn_cfg_path + "\" } }";
    init_param_.callback.handler   = avvtnCallback;
    init_param_.callback.user_data = this;
    init_param_.input              = avvtn_input_str.c_str();
    ret                            = (int)avvtn_api_init(&avvtn_cap_, &init_param_);
    // ret非0代表失败了
    CHECK_RET(ret);

    // 2、初始化 aiui(可选，如果接入自己的大模型和识别引擎则将这块剥离)
    // aiui_init_param_t aiui_init_param;
    // aiui_init_param.param.cfg_path     = aiui_cfg_path;
    // aiui_init_param.callback.handler   = aiuiCallback;
    // aiui_init_param.callback.user_data = this;
    // ret                                = aiui_wrapper_.Init(aiui_init_param);
    // CHECK_RET(ret);

    // 3、初始化视频采集
    // ret = video_cap_.Start(this, videoCaptureCallback);
    // CHECK_RET(ret);
    // 4、初始化音频采集
    ret = audio_cap_.Start(this, audioCaptureCallback);
    CHECK_RET(ret);

    // test_avvtn();
    return 0;
}

// 销毁
int AvvtnCapture::Destory()
{
    int ret = 0;
    // 1、停止视频采集
    // ret = video_cap_.Stop();
    // CHECK_RET(ret);
    // std::cout << "video_cap_.Stop() success" << std::endl;

    // 2、停止音频采集
    ret = audio_cap_.Stop();
    CHECK_RET(ret);
    std::cout << "audio_cap_.Stop() success" << std::endl;

    // 3、销毁多模态降噪引擎
    avvtn_api_destroy(avvtn_cap_);
    std::cout << "avvtn_api_destroy() success" << std::endl;

    // 4、销毁AIUI
    // aiui_wrapper_.Destory();
    return 0;
}

// 测试多模态降噪引擎
int AvvtnCapture::test_avvtn()
{
    int ret = 0;
    // 测试设置波束
    ret = test_set_beam("{\"params\":{\"beam\":\"1\"}}");
    if (ret != 0)
    {
        std::cerr << "Failed to set beam" << std::endl;
        return ret;
    }
    // 测试修改参数
    ret = test_set_param("{\"params\":{\"cae_mode\":\"ivw\"}}");
    if (ret != 0)
    {
        std::cerr << "Failed to set param" << std::endl;
        return ret;
    }

    ret = test_set_param("{\"params\":{\"log_save\":\"1\"}}");
    if (ret != 0)
    {
        std::cerr << "Failed to set param" << std::endl;
        return ret;
    }

    // 测试生成关键词 具体步骤 1、评估唤醒词（可选） 2、生成唤醒词 3、添加唤醒词 4、移除唤醒词
    // 为了测试我这边都没判断ret返回值，实际使用中请根据ret返回值来判断是否成功 0表示成功 非0表示失败

    // 1、评估唤醒词（测试语料 一一一一）
    // 注意 输入的格式必须是GBK，如果是UTF-8则返回的都是A等级
    // 可选，也可以不做评估直接生成唤醒词，建议只有A等级的词才生成唤醒词
    // 返回的json格式为：{ "params":{ "level":"A" } }
    // 其中level为A表示这个关键词的优秀等级 A为优秀 B为良好 C为一般
    // 用户可以根据这个等级来决定是否使用这个关键词 推荐A才保存唤醒词资源
    const char gbk_word_bytes[] = { 0xd2, 0xbb, 0xd2, 0xbb, 0xd2, 0xbb, 0xd2, 0xbb, 0x00 };
    ret                         = test_evaluate_keyword(gbk_word_bytes);
    if (ret != 0)
    {
        std::cerr << "Failed to evaluate keyword" << std::endl;
        // return ret;
    }
    // 2、生成唤醒词
    // 经过第一步的评估后，如果等级为A，则可以生成唤醒词
    // 返回的二进制文件为唤醒词资源，可以用于添加唤醒词，自行选择是否保存以及保存地址
    // 这一步不需要转gbk 直接utf-8即可，如果要生成多个唤醒词资源，请在每个词中间添加英文逗号
    ret = test_generate_keyword("{ \"params\":{ \"word\":\"hello dog\" } }", "./xatx.bin");
    if (ret != 0)
    {
        std::cerr << "Failed to generate keyword" << std::endl;
        return ret;
    }
    ret = test_generate_keyword("{ \"params\":{ \"word\":\"小明小明,小美小美,小红小红\" } }", "./xmxm.bin");
    if (ret != 0)
    {
        std::cerr << "Failed to generate keyword" << std::endl;
        return ret;
    }

    // 3、添加唤醒词
    // 返回的json文件内容如下：{ "params":{ "result":"0", "id":"500" } }
    // 其中result为0表示成功，id为关键词的ID(如果后续删除时，需要用到 比如小塔小塔的id是500)
    // 注意 一个资源文件一个id,比如小明小明，小美小美，小红小红就一个id。
    ret = test_add_keyword("./xatx.bin");
    if (ret != 0)
    {
        std::cerr << "Failed to add keyword" << std::endl;
        return ret;
    }
    ret = test_add_keyword("./xmxm.bin");
    if (ret != 0)
    {
        std::cerr << "Failed to add keyword" << std::endl;
        return ret;
    }

    // 4、移除唤醒词
    // 返回的json文件内容如下：{ "params":{ "result":"0" } }
    // 其中result为0表示成功
    // ret = test_remove_keyword("{ \"params\":{ \"id\":\"600\" } }");
    // if (ret != 0)
    // {
    //     std::cerr << "Failed to remove keyword" << std::endl;
    //     return ret;
    // }

    return 0;
}

// 视频回调
void AvvtnCapture::videoCaptureCallback(void *userdata, const void *image, int width, int height)
{
    AvvtnCapture *self                        = (AvvtnCapture *)userdata;
    avvtn_interact_info_t avvtn_interact_info = {};
    avvtn_interact_info.type                  = AVVTN_INTERACT_TYPE_FEED_VIDEO;
    avvtn_interact_info.in.raw                = const_cast<void *>(image);
    avvtn_interact_info.in.raw_size           = width * height * 3;
    // 获取当前时间戳（毫秒级）
    auto now          = std::chrono::system_clock::now();
    auto timestamp_ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()).count();
    char timestamp_str[256];
    snprintf(timestamp_str, sizeof(timestamp_str), "{\"params\":{\"timestamp\":%ld}}", timestamp_ms);
    avvtn_interact_info.in.str      = timestamp_str;
    avvtn_interact_info.in.str_size = strlen(timestamp_str) + 1;
    avvtn_api_interact(self->avvtn_cap_, &avvtn_interact_info);
    return;
}

// 音频回调
void AvvtnCapture::audioCaptureCallback(void *userdata, const void *audio, int len)
{
    AvvtnCapture *self                        = (AvvtnCapture *)userdata;
    avvtn_interact_info_t avvtn_interact_info = {};
    avvtn_interact_info.type                  = AVVTN_INTERACT_TYPE_FEED_AUDIO;
    avvtn_interact_info.in.raw                = const_cast<void *>(audio);
    avvtn_interact_info.in.raw_size           = len;

    // 获取当前时间戳（毫秒级）
    auto now          = std::chrono::system_clock::now();
    auto timestamp_ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()).count();
    char timestamp_str[256];
    snprintf(timestamp_str, sizeof(timestamp_str), "{\"params\":{\"timestamp\":%ld}}", timestamp_ms);
    avvtn_interact_info.in.str      = timestamp_str;
    avvtn_interact_info.in.str_size = strlen(timestamp_str) + 1;
    avvtn_api_interact(self->avvtn_cap_, &avvtn_interact_info);

    return;
}

// 多模态降噪引擎回调
int AvvtnCapture::avvtnCallback(avvtn_callback_data_t *data_p, void *user_data)
{
    AvvtnCapture *self = static_cast<AvvtnCapture *>(user_data);
    // 根据回调类型进行不同的处理
    switch (data_p->type)
    {
        // 降噪音频回调，这个数据是一直对外抛出的，无论有没有声音。
        case AVVTN_CALLBACK_TYPE_AUDIO_CAE:
        {
            self->handleAudioCAE(data_p);
        }
        break;
        // 识别音频回调，这个数据是只有有声音时才对外抛出的。
        case AVVTN_CALLBACK_TYPE_AUDIO_REC:
        {
            self->handleAudioRec(data_p);
        }
        break;
        // 人脸识别回调，多模态模式下一直对外抛出
        case AVVTN_CALLBACK_TYPE_FACE_REC:
        {
            // self->handleFaceRecognition(data_p);
        }
        break;
        // 唤醒事件回调，注意，一次唤醒会抛出两次，一次带角度，一次不带角度。
        case AVVTN_CALLBACK_TYPE_AUDIO_WAKE:
        {
            self->handleAudioWake(data_p);
        }
        break;
        default:
            break;
    }
    return 0;
}
