// Login form. The server sets an HttpOnly cookie and decides which panel "/" shows (coach or athlete).
const $=id=>document.getElementById(id);
$("form").onsubmit=async ev=>{
  ev.preventDefault();const b=$("form").querySelector("button");b.disabled=true;$("msg").textContent="";
  try{
    const r=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:$("username").value,password:$("password").value})});
    if(r.ok){location.href="/";return}
    $("msg").textContent=(await r.json()).error||"Giriş yapılamadı";
  }catch(e){$("msg").textContent="Sunucuya ulaşılamadı"}
  b.disabled=false;
};
