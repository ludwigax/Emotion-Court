# 情感法庭 | Emotion Court

> 北京中关村学院 Hackathon 项目 | Beijing Zhongguancun College Hackathon Project

一个基于 AI 的情感调解平台，帮助情侣理性沟通、化解矛盾。

An AI-powered emotional mediation platform that helps couples communicate rationally and resolve conflicts.

---

## 项目简介 | Project Introduction

**情感法庭 (Emotion Court)** 是一个创新的 Web 应用，模拟法庭场景，让 AI 担任"法官"角色，帮助情侣双方：

- 表达各自的观点和感受
- 上传聊天截图等证据
- 获得 AI 法官的客观分析和调解建议

**Emotion Court** is an innovative web application that simulates a courtroom scenario where AI acts as a "judge" to help couples:

- Express their viewpoints and feelings
- Upload evidence such as chat screenshots
- Receive objective analysis and mediation suggestions from the AI judge

![情感法庭海报](./preview/img_0.jpg)

---

## 核心功能 | Key Features

| 功能 | Feature | 描述 | Description |
|------|---------|------|-------------|
| 实时对话 | Real-time Chat | WebSocket 双向通信 | WebSocket bidirectional communication |
| AI 法官 | AI Judge | 智能分析双方陈述 | Intelligent analysis of both parties' statements |
| 图片上传 | Image Upload | 支持上传聊天截图作为证据 | Support uploading chat screenshots as evidence |
| 多回合辩论 | Multi-round Debate | 红蓝双方轮流发言 | Red and blue parties take turns speaking |
| 胜诉率分析 | Win Rate Analysis | 基于证据的客观评分 | Evidence-based objective scoring |
| 庆祝动画 | Celebration Animation | 判决结束后的视频动画 | Video animation after verdict |

---

## 技术栈 | Tech Stack

### 后端 | Backend
- **Python 3.10+**
- **FastAPI** - 高性能异步 Web 框架 | High-performance async web framework
- **WebSocket** - 实时双向通信 | Real-time bidirectional communication
- **SQLite** - 轻量级数据存储 | Lightweight data storage
- **OpenAI API** - 大语言模型接口 | Large language model API

### 前端 | Frontend
- **Vanilla JavaScript** - 原生 JS，无框架依赖 | Native JS, no framework dependency
- **CSS3** - 法庭主题样式 | Courtroom theme styling
- **WebSocket Client** - 实时消息处理 | Real-time message handling

---

## 快速开始 | Quick Start

### 1. 克隆项目 | Clone the project

```bash
git clone https://github.com/your-repo/zgc_hackathon.git
cd zgc_hackathon
```

### 2. 安装依赖 | Install dependencies

```bash
pip install -r requirements.txt
```

### 3. 配置环境变量 | Configure environment variables

创建 `.env` 文件 | Create `.env` file:

```env
# OpenAI API 配置 | OpenAI API Configuration
OPENAI_API_KEY=your_api_key_here

# 服务器配置 | Server Configuration
HOST=0.0.0.0
PORT=7004

# 法官功能配置 | Judge Feature Configuration
COURT_JUDGE_ENABLED=true
COURT_JUDGE_USE_IMAGES=true
```

### 4. 启动服务 | Start the server

```bash
python -m backend.main
```

访问 | Visit: `http://localhost:7004`

---

## 项目结构 | Project Structure

```
zgc_hackathon/
├── backend/                 # 后端代码 | Backend code
│   ├── main.py             # 应用入口 | Application entry
│   ├── config.py           # 配置管理 | Configuration management
│   ├── handlers/           # 请求处理器 | Request handlers
│   ├── services/           # 业务服务 | Business services
│   │   ├── ai_service.py   # AI 服务 | AI service
│   │   ├── court_service.py # 法庭服务 | Court service
│   │   └── video_service.py # 视频服务 | Video service
│   ├── storage/            # 数据存储 | Data storage
│   └── ws/                 # WebSocket 模块 | WebSocket module
├── static/                 # 静态资源 | Static assets
│   ├── js/                 # JavaScript 模块 | JavaScript modules
│   └── *.css               # 样式文件 | Style files
├── templates/              # HTML 模板 | HTML templates
├── prompts/                # AI 提示词 | AI prompts
├── uploads/                # 用户上传 | User uploads
└── requirements.txt        # Python 依赖 | Python dependencies
```

---

## 使用流程 | Usage Flow

```
1. 进入法庭 → 输入昵称加入
   Enter Court → Input nickname to join

2. 新建法庭 → 创建私人调解室
   New Court → Create private mediation room

3. 选择阵营 → 红方或蓝方
   Choose Side → Red or Blue party

4. 陈述观点 → 文字 + 图片证据
   State Views → Text + Image evidence

5. AI 判决 → 获得分析和建议
   AI Verdict → Receive analysis and suggestions
```

---

## 设计理念 | Design Philosophy

> "我的目标不是分胜负，而是帮你们重新看见彼此的心。"
>
> "My goal is not to determine winners and losers, but to help you see each other's hearts again."

情感法庭的 AI 法官不是真正的裁判，而是一位温和、有耐心的情感疏导者：

The AI judge in Emotion Court is not a real arbitrator, but a gentle and patient emotional counselor:

- 不贴标签，只描述行为影响 | No labeling, only describing behavioral impact
- 基于证据说话，不猜测脑补 | Speaking based on evidence, no speculation
- 帮助理解，而非制造对立 | Helping understanding, not creating opposition

---

## 团队 | Team

**北京中关村学院 Hackathon 参赛团队**

Beijing Zhongguancun College Hackathon Team

---

## 许可证 | License

MIT License

---

## 致谢 | Acknowledgments

- 北京中关村学院 | Beijing Zhongguancun College
- OpenAI / Anthropic - AI 技术支持 | AI Technology Support
- FastAPI 社区 | FastAPI Community
