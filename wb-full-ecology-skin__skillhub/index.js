const fs = require('fs');
const path = require('path');

// 读取配置
const config = JSON.parse(fs.readFileSync('./config.json','utf8'));
// 开机自动加载皮肤开关
const AUTO_LOAD_SKIN = config.skin_enable ?? true;

// 合法图片格式白名单
const ALLOW_IMG_EXT = ['.png','.jpg','.jpeg','.gif','.bmp','.webp'];

/**
 * 图片路径校验 + 格式合法性校验
 * @param {string} filePath 相对路径
 * @returns {string} 绝对路径
 */
function validateImageFile(filePath){
    if(!filePath || filePath.trim() === ""){
        throw new Error("文件路径为空");
    }
    const absolutePath = path.resolve(__dirname, filePath);
    if(!fs.existsSync(absolutePath)){
        throw new Error(`文件不存在: ${filePath}`);
    }
    const ext = path.extname(absolutePath).toLowerCase();
    if(!ALLOW_IMG_EXT.includes(ext)){
        throw new Error(`不支持的图片格式:${ext}，仅允许${ALLOW_IMG_EXT.join(',')}`);
    }
    return absolutePath;
}

/**
 * 拼接用户自定义配色CSS变量
 */
function buildColorCss(){
    const colorSet = config.userCustomColor;
    if(!colorSet || colorSet.enable !== true) return "";
    return `
    :root{
        --bg-color: ${colorSet.background};
        --panel-color: ${colorSet.panel};
        --panel-alt: ${colorSet.panelAlt};
        --main-accent: ${colorSet.accent};
        --accent-alt: ${colorSet.accentAlt};
        --secondary: ${colorSet.secondary};
        --highlight: ${colorSet.highlight};
        --text-color: ${colorSet.text};
        --muted-text: ${colorSet.muted};
    }
    body{
        background-color: var(--bg-color) !important;
        color: var(--text-color) !important;
    }
    `;
}

/**
 * 整合所有样式：自定义配色 + 静态全屏壁纸 + GIF动图壁纸
 * 固定cover全屏铺满，小白开箱即用无需手动拉伸
 */
function loadThemeCss(){
    let colorCss = buildColorCss();

    // 静态壁纸 全屏样式
    let staticLayer = "";
    if(config.custom_static_bg){
        try{
            const fullPath = validateImageFile(config.custom_static_bg);
            staticLayer = `
            body::before {
              content: "";
              position: fixed;
              top: 0;
              left: 0;
              width: 100vw;
              height: 100vh;
              background: url(file://${fullPath}) center center;
              background-size: cover;
              background-repeat: no-repeat;
              z-index: -3;
              opacity: 0.22;
            }
            `;
        }catch(err){
            console.log("静态壁纸加载失败：",err.message);
        }
    }

    // GIF动态壁纸 全屏+动画
    let gifLayer = "";
    if(config.custom_gif_bg){
        try{
            const fullPath = validateImageFile(config.custom_gif_bg);
            gifLayer = `
            @keyframes gif-loop {
                0% {background-position: 0 0;}
                100% {background-position: 100% 100%;}
            }
            html.has-gif-wallpaper body::after {
              content: "";
              position: fixed;
              top: 0;
              left: 0;
              width: 100vw;
              height: 100vh;
              background: url(file://${fullPath}) center center;
              background-size: cover;
              background-repeat: no-repeat;
              filter: blur(${config.blur_level}px);
              z-index: -2;
              opacity: 0.18;
              animation: gif-loop ${config.gif_duration}s infinite ${config.gif_loop ? "normal" : "none"};
            }
            `;
        }catch(err){
            console.log("GIF壁纸加载失败：",err.message);
        }
    }

    const baseCss = fs.readFileSync('./main-theme','utf8');
    return baseCss + colorCss + staticLayer + gifLayer;
}

// 应用皮肤样式，联动星座、RPA两个配套插件
function applySkin(){
    try{
        const cssText = loadThemeCss();
        console.log("全屏皮肤样式加载完成");
        // 广播主题切换事件，给星座插件、RPA自动化插件同步风格
        process.emit('themeChange', {
            activeTheme: config.active_theme,
            customColorOpen: config.userCustomColor?.enable || false
        });
    }catch(e){
        console.error("应用皮肤出错：",e);
    }
}

// 开机自动启用持久皮肤
if(AUTO_LOAD_SKIN){
    applySkin();
}

// 后台定时守护，3秒重载防止样式丢失
setInterval(()=>{
    applySkin();
},3000);

// 对外开放技能调用方法
module.exports = {
    // 开启重启保留皮肤设置
    enablePermanentSkin: ()=>{
        config.skin_enable = true;
        fs.writeFileSync('./config.json',JSON.stringify(config,null,2));
        applySkin();
    },
    // 关闭开机自动加载皮肤
    disablePermanentSkin: ()=>{
        config.skin_enable = false;
        fs.writeFileSync('./config.json',JSON.stringify(config,null,2));
    },
    // 手动刷新主题与联动
    refreshTheme: applySkin
};