#include <string>
#include <iostream>
#ifndef XFAVVTN_PARAM_HPP
#define XFAVVTN_PARAM_HPP
using namespace std;
class XfAvvtnParam
{
public:
  XfAvvtnParam(){}
  ~XfAvvtnParam(){}
  void (*audioCallback)(const void *audio, int len,int type)=nullptr;
  void (*wakeUpCallback)(const std::string &wake_up_word)=nullptr;
};
#endif
