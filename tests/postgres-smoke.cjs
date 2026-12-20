const {PGlite} = require("@electric-sql/pglite");
const {PGLiteSocketServer} = require("@electric-sql/pglite-socket");
const {spawn} = require("node:child_process");
async function main(){
  const db=await PGlite.create();
  const server=new PGLiteSocketServer({db, port:55473, host:"127.0.0.1"});
  await server.start();
  try {
    const child=spawn(process.argv[2]||"python",["tests/postgres_smoke.py"],{stdio:"inherit"});
    const code=await new Promise((resolve,reject)=>{child.on("exit",resolve);child.on("error",reject)});
    if(code!==0)process.exitCode=1;
  } finally {await server.stop();await db.close();}
}
main().catch(err=>{console.error(err);process.exitCode=1;});
