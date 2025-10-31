const messagesEl = document.getElementById("messages");
const chatForm = document.getElementById("chatForm");
const promptEl = document.getElementById("prompt");
const sendBtn = document.getElementById("sendBtn");
const clearBtn = document.getElementById("clearBtn");
const themeBtn = document.getElementById("themeBtn");
const themeLabel = document.querySelector(".theme-label");

function scrollToBottom(){ messagesEl.scrollTop = messagesEl.scrollHeight; }

function bubble(content, role="bot"){
  const row = document.createElement("div");
  row.className = `msg-row ${role==="user" ? "user-row":""}`;
  const b = document.createElement("div");
  b.className = role==="user" ? "user-bubble" : "bot-bubble";
  b.innerText = content;
  row.appendChild(b);
  messagesEl.appendChild(row);
  scrollToBottom();
  return b;
}

function typingBubble(){
  const row = document.createElement("div"); row.className="msg-row";
  const b = document.createElement("div"); b.className="bot-bubble";
  b.innerHTML = `<span class="typing"><span class="dot"></span><span class="dot"></span><span class="dot"></span></span>`;
  row.appendChild(b); messagesEl.appendChild(row); scrollToBottom();
  return row;
}

function setBusy(busy){ sendBtn.disabled = busy; promptEl.disabled = busy; }

// رسالة افتتاحية خفيفة ومحايدة
bubble("مرحبًا! اكتب سؤالك وسيتم الرد بما يتوافر في ملفات المدرسة.", "bot");

chatForm.addEventListener("submit", async (e)=>{
  e.preventDefault();
  const q = (promptEl.value || "").trim();
  if(!q) return;

  bubble(q, "user");
  promptEl.value = ""; setBusy(true);
  const loader = typingBubble();

  try{
    const res = await fetch("/ask", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ query: q })
    });
    const data = await res.json();
    loader.remove();

    let answer = (data && data.answer || "").trim();
    if(!answer) answer = "⚠️ لا توجد استجابة حالياً. حاول مجددًا.";
    bubble(answer, "bot");
  }catch(err){
    loader.remove();
    bubble("⚠️ خطأ في الاتصال بالخادم. تأكد أن التطبيق يعمل.", "bot");
  }finally{
    setBusy(false); promptEl.focus();
  }
});

// Clear
clearBtn?.addEventListener("click", ()=>{
  messagesEl.innerHTML = "";
  bubble("تم تفريغ المحادثة. يمكنك البدء بسؤال جديد.", "bot");
});

// Theme toggle
// Theme toggle
function applyTheme() {
  const isDark = document.documentElement.classList.contains("dark");
  themeLabel.textContent = isDark ? "الوضع الفاتح" : "الوضع الداكن";
}

themeBtn.addEventListener("click", () => {
  const root = document.documentElement;
  if (root.classList.contains("dark")) {
    root.classList.remove("dark");
    localStorage.theme = "light";
    document.body.classList.add("bg-zinc-50");
    document.body.classList.remove("bg-[#0f172a]");
  } else {
    root.classList.add("dark");
    localStorage.theme = "dark";
    document.body.classList.remove("bg-zinc-50");
    document.body.classList.add("bg-[#0f172a]");
  }
  applyTheme();
});
applyTheme();


// Enter للإرسال + Shift+Enter لسطر جديد
promptEl.addEventListener("keydown",(e)=>{
  if(e.key==="Enter" && !e.shiftKey){ e.preventDefault(); sendBtn.click(); }
});
