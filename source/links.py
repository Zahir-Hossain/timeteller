# Puts "All of them" and "Next" at the foot of every project page, from the order in projects.js. Safe to run again.
import re,os
root=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..'); L=re.findall(r"\['([a-z0-9-]+)', '([^']+)'\]",open(root+'/projects.js').read()); css='<style id="more">.more{max-width:1160px;margin:0 auto;padding:0 clamp(18px,4vw,60px) clamp(48px,7vw,90px);display:flex;flex-wrap:wrap;gap:6px 34px;font:400 clamp(24px,2.4vw,32px)/1.2 var(--serif)}.more a{padding:8px 0;text-underline-offset:5px}</style>'
for i,(d,n) in enumerate(L):
    p=f'{root}/{d}/index.html'; s=open(p).read(); s=re.sub(r'<style id="more">.*?</style>\n?','',s,flags=re.S); s=re.sub(r'<nav class="more".*?</nav>\n?','',s,flags=re.S); q,m=L[(i+1)%len(L)]
    s=s.replace('</head>',css+'\n</head>',1); a=s.rindex('</main>'); s=s[:a]+f'<nav class="more" aria-label="More projects"><a href="../{q}/index.html">Next: {m}</a><a href="../index.html">All of them</a></nav>\n'+s[a:]; open(p,'w').write(s); print(d,'->',q)
