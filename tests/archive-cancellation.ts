/** Cancelled/expired writes report uncertainty; never saved. */
import assert from 'node:assert/strict'
import {operate} from './gateway-fixture.ts'
const runtime={aidb_root:process.env.AIDB_TEST_ROOT!,python:process.env.AIDB_TEST_PYTHON!}
const controller=new AbortController()
const pending=operate('archive',{directory:'missing'},{session_id:'cancel-test',workspace:'/tmp'},runtime,controller.signal)
controller.abort()
const value=await pending
assert.ok(value&&typeof value==='object'&&!Array.isArray(value))
assert.equal(value.status,'write_unverified')
assert.equal(value.readback_verified,false)
console.log('PASS cancelled archive returns unknown write outcome without success')
